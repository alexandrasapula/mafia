import logging
from asgiref.sync import async_to_sync
from channels.layers import get_channel_layer


logger = logging.getLogger(__name__)


def group_public(code) -> str:
    return f"game.{code}"


def group_user(code, user_id) -> str:
    return f"game.{code}.user.{user_id}"


def group_mafia(code) -> str:
    return f"game.{code}.mafia"


def group_dead(code) -> str:
    return f"game.{code}.dead"


def notify_state_changed(code: str) -> None:
    try:
        layer = get_channel_layer()
        async_to_sync(layer.group_send)(group_public(code), {"type": "state.changed"})
    except Exception:
        logger.exception("notify_state_changed failed for game %s", code)


def notify_chat(code, channel, message_id) -> None:
    groups = {
        "public": group_public,
        "mafia": group_mafia,
        "dead": group_dead
    }
    try:
        layer = get_channel_layer()
        async_to_sync(layer.group_send)(groups[channel](code), {"type": "chat.message", "message_id": message_id})
    except Exception:
        logger.exception("notify_chat failed for game %s", code)


def notify_game_closed(code: str) -> None:
    try:
        layer = get_channel_layer()
        async_to_sync(layer.group_send)(group_public(code), {"type": "game.closed"})
    except Exception:
        logger.exception("notify_game_closed failed for game %s", code)
