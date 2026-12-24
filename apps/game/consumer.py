from channels.db import database_sync_to_async
from channels.generic.websocket import AsyncWebsocketConsumer
from . import selectors, services, rules
from .exceptions import GameNotFound, GameError, NotInGame
from .realtime import group_public, group_user, group_mafia, group_dead
from .enums import Role, Phase, ChatChannel
import logging
import json
from asgiref.sync import sync_to_async
from .models import ChatMessage
from django.template.loader import render_to_string


logger = logging.getLogger(__name__)
MAX_MESSAGE_LEN = 2000
BAD_REQUEST = "Incorrect request"


class GameConsumer(AsyncWebsocketConsumer):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.joined_groups: set[str] = set()
        self.code = None

    async def connect(self):
        user = self.scope["user"]
        if not user.is_authenticated:
            await self.close(code=4401)
            return
        self.code = self.scope['url_route']['kwargs']['code']
        try:
            player = await database_sync_to_async(selectors.get_player_or_none)(self.code, user.id)
        except GameNotFound:
            await self.close(code=4404)
            return
        if player is None:
            await self.close(code=4403)
            return
        await self.accept()
        await self._sync_groups()
        await self.push_state()
        await self.push_chat_history()

    async def _sync_groups(self):
        user = self.scope["user"]
        player = await database_sync_to_async(selectors.get_player_or_none)(self.code, user.id)
        if player is None:
            return
        wanted = {group_public(self.code), group_user(self.code, user.id)}
        if player.role == Role.MAFIA:
            wanted.add(group_mafia(self.code))
        if not player.is_alive:
            wanted.add(group_dead(self.code))
        for group in wanted - self.joined_groups:
            await self.channel_layer.group_add(group, self.channel_name)
        for group in self.joined_groups - wanted:
            await self.channel_layer.group_discard(group, self.channel_name)
        self.joined_groups = wanted

    async def disconnect(self, code):
        for group in list(self.joined_groups):
            try:
                await self.channel_layer.group_discard(group, self.channel_name)
            except Exception:
                logger.exception("group_discard failed for %s", group)
        self.joined_groups.clear()

    async def receive(self, text_data=None, bytes_data=None):
        if bytes_data or text_data is None or len(text_data) > MAX_MESSAGE_LEN:
            logger.warning("Ignored invalid websocket frame in game %s", self.code)
            return
        try:
            data = json.loads(text_data)
        except json.JSONDecodeError:
            await self.send_toast(BAD_REQUEST)
            return
        if not isinstance(data, dict):
            await self.send_toast(BAD_REQUEST)
            return
        data.pop("HEADERS", None)
        user = self.scope["user"]
        action = data.get("action")
        try:
            if action == "start":
                await database_sync_to_async(services.start_game)(code=self.code, user=user)
            elif action == "night_action":
                target = int(data["target"])
                await database_sync_to_async(services.submit_night_action)(code=self.code, user=user, target_player_id=target)
            elif action == "vote":
                raw = data.get("target")
                target = int(raw) if raw not in (None, "") else None
                await database_sync_to_async(services.submit_vote)(code=self.code, user=user, target_player_id=target)
            elif action == "chat":
                channel = data["channel"]
                text = data["text"]
                if not isinstance(channel, str) or not isinstance(text, str):
                    raise ValueError
                await database_sync_to_async(services.post_chat_message)(code=self.code, user=user, channel=channel, text=text)
            elif action == "leave":
                await database_sync_to_async(services.leave_game)(code=self.code, user=user)
                await self.close(code=4411)
            elif action == "delete":
                await database_sync_to_async(services.delete_game)(code=self.code, user=user)
            else:
                await self.send_toast(BAD_REQUEST)
        except (ValueError, KeyError, TypeError):
            await self.send_toast(BAD_REQUEST)
        except GameError as e:
            await self.send_toast(e.message)
        except Exception:
            logger.exception("Unhandled error in recieve (game %s, action %s)", self.code, action)
            await self.send_toast("Something went wrong")

    async def state_changed(self, event):
        await self._sync_groups()
        await self.push_state()

    async def push_state(self):
        user = self.scope["user"]
        try:
            view = await database_sync_to_async(selectors.get_player_view)(code=self.code, user_id=user.id)
        except (GameNotFound, NotInGame):
            await self.close(code=4403)
            return
        html = await sync_to_async(render_to_string)("game/partials/state.html", {"view": view})
        await self.send(text_data=html)

    async def push_chat_history(self):
        user = self.scope["user"]
        def load():
            view = selectors.get_player_view(code=self.code, user_id=user.id)
            return selectors.get_chat_history(view.game, view.me, limit=50)
        try:
            messages = await database_sync_to_async(load)()
        except (GameNotFound, NotInGame):
            return
        html = await sync_to_async(render_to_string)("game/partials/chat_history.html", {"messages": messages})
        await self.send(text_data=html)

    async def chat_message(self, event):
        user = self.scope["user"]
        try:
            message = await database_sync_to_async(ChatMessage.objects.select_related("author__user").get)(pk=event["message_id"])
            view = await database_sync_to_async(selectors.get_player_view)(code=self.code, user_id=user.id)
        except (ChatMessage.DoesNotExist, GameError):
            return
        role = Role(view.me.role) if view.me.role else None
        if not rules.can_read(ChatChannel(message.channel), role, view.me.is_alive, Phase(view.phase)):
            return
        html = await sync_to_async(render_to_string)("game/partials/chat_message.html", {"message": message, "view": view})
        await self.send(text_data=html)

    async def send_toast(self, text):
        html = await sync_to_async(render_to_string)("game/partials/toast.html", {"text": text})
        await self.send(text_data=html)

    async def game_closed(self, event):
        await self.close(code=4410)
