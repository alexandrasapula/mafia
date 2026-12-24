import secrets
from  django.db import IntegrityError, transaction
from apps.accounts.models import User
from .enums import Phase, Role, EventKind, ActionKind, Team, ChatChannel
from .exceptions import AlreadyInActiveGame, GameNotFound, GameAlreadyStarted, GameFull, NotInGame, NotHost, NotEnoughPlayers, NoNightAction, WrongPhase, PlayerDead, InvalidTarget, AlreadyActed, InvalidMessage, ChatForbidden, RateLimited
from .models import Game, Player, GameEvent, EventKind, NightAction, Vote, ChatMessage
from django.db.models import Max
from . import rules
from django.utils import timezone
from datetime import timedelta
from collections import Counter
from .realtime import notify_state_changed, notify_chat, notify_game_closed
from django.core.cache import cache
from .tasks import schedule_phase_timer
import logging


logger = logging.getLogger(__name__)


CODE_ALPHABET = "ABCDEFGHJKLMNPQRSTUWXYZ23456789"
CODE_ATTEMPTS = 5
MAX_PLAYERS = 12
MAX_CHAT_LEN = 300
CHAT_RATE_LIMIT = 5
CHAT_RATE_WINDOW = 10
PHASE_MESSAGES = {
    Phase.NIGHT: "Night comes. The town is sleep",
    Phase.DAY_DISCUSSION: "Day comes. Wake up",
    Phase.DAY_VOTING: "Its vote time"
}


def generate_code(length: int = 6) -> str:
    return "".join(secrets.choice(CODE_ALPHABET) for _ in range(length))


def create_game(*, host: User) -> Game:
    with transaction.atomic():
        in_active_game = (
            Player.objects.filter(user=host).exclude(game__phase=Phase.FINISHED).exists()
        )
        if in_active_game:
            raise AlreadyInActiveGame()
        for _ in range(CODE_ATTEMPTS):
            try:
                with transaction.atomic():
                    game = Game.objects.create(code=generate_code(), host=host)
                break
            except IntegrityError:
                continue
        else:
            raise RuntimeError("Sorry, cannot generate uniqe code")
        Player.objects.create(game=game, user=host, seat=1)
        logger.info("game created game=%s user=%s", game.code, host.id)
    return game


def join_game(*, code:str, user: User) -> Player:
    with transaction.atomic():
        game = Game.objects.select_for_update().filter(code=code.upper().strip()).first()
        if game is None:
            raise GameNotFound()
        existing = Player.objects.filter(game=game, user=user).first()
        if existing is not None:
            return existing
        if game.phase != Phase.LOBBY:
            raise GameAlreadyStarted
        if game.players.count() >= MAX_PLAYERS:
            raise GameFull()
        in_other_game = (
            Player.objects.filter(user=user).exclude(game__phase=Phase.FINISHED).exists()
        )
        if in_other_game:
            raise AlreadyInActiveGame()
        seat = (game.players.aggregate(m=Max("seat"))["m"] or 0) + 1
        player = Player.objects.create(game=game, user=user, seat=seat)
        logger.info("player joined game=%s user=%s", game.code, user.id)
        GameEvent.objects.create(
            game=game, 
            day_number=game.day_number, 
            kind=EventKind.PLAYER_JOINED,
            payload={"seat": seat},
        )
        transaction.on_commit(lambda: notify_state_changed(game.code))
    return player


def leave_game(*, code: str, user: User) -> None:
    with transaction.atomic():
        game = _lock_game(code)
        player = _get_player(game, user.id)
        if game.phase != Phase.LOBBY:
            return WrongPhase()
        player.delete()
        game_code = game.code
        logger.info("player left game=%s user=%s", game.code, user.id)
        earliest = game.players.select_related("user").order_by("joined_at", "id").first()
        if earliest is None:
            game.delete()
            transaction.on_commit(lambda: notify_game_closed(game_code))
            return
        if game.host_id == user.id:
            game.host = earliest.user
            game.save(update_fields=["host"])
        transaction.on_commit(lambda: notify_state_changed(game_code))


def delete_game(*, code: str, user: User) -> None:
    with transaction.atomic():
        game = _lock_game(code)
        if game.host_id != user.id:
            raise NotHost()
        if game.phase != Phase.LOBBY:
            raise WrongPhase()
        game_code = game.code
        game.delete()
        transaction.on_commit(lambda: notify_game_closed(game_code))


def _lock_game(code: str) -> Game:
    game = Game.objects.select_for_update().filter(code=code.upper().strip()).first()
    if game is None:
        raise GameNotFound()
    return game


def  _lock_game_by_id( game_id: int) -> Game | None:
    game = Game.objects.select_for_update().filter(pk=game_id).first()
    return game


def _get_player(game: Game, user_id: int) -> Player:
    player = Player.objects.filter(game=game, user_id=user_id).first()
    if player is None:
        raise NotInGame()
    return player


def _kill(player: Player, day: int, cause: str) -> None:
    player.is_alive = False
    player.died_on_day = day
    player.death_cause = cause
    player.save(update_fields=["is_alive", "died_on_day", "death_cause"])


def _alive_roles(game) -> dict[int, Role]:
    return {
        p.id: Role(p.role)
        for p in game.players.filter(is_alive=True).exclude(role__isnull=True)
    }


def _finish_game(game: Game, winner: Team) -> None:
    game.phase = Phase.FINISHED
    game.winner = winner
    game.finished_at = timezone.now()
    game.phase_ends_at = None
    game.phase_version += 1
    game.save()
    roles = {p.id: p.role for p in game.players.all()}
    GameEvent.objects.create(
        game=game,
        day_number=game.day_number,
        kind=EventKind.GAME_OVER,
        payload={"winner": str(winner.value), "roles": roles},
    )
    winner_text = "Mafia" if winner == Team.MAFIA else "Civilian"
    _post_system_message(game, f"Game over. Winners: {winner_text}")
    code = game.code
    transaction.on_commit(lambda: notify_state_changed(code))


def _check_and_finish_or(game: Game, next_phase: Phase) -> None:
    winner = rules.check_winner(_alive_roles(game))
    if winner is None:
        _enter_phase(game, next_phase)
    else:
        _finish_game(game, winner)
        logger.info("game finished game=%s winner=%s", game.code, winner.value)


def _finish_night(game: Game) -> None:
    actions = list(NightAction.objects.filter(game=game, day_number=game.day_number))
    mafia_votes = {a.actor_id: a.target_id for a in actions if a.kind == ActionKind.KILL}
    heal = next((a.target_id for a in actions if a.kind == ActionKind.HEAL), None)
    result = rules.resolve_night(mafia_votes, heal)
    if result.killed_id:
        victim = Player.objects.get(pk=result.killed_id, game=game)
        _kill(victim, game.day_number, cause="KILLED")
    GameEvent.objects.create(
        game=game,
        day_number=game.day_number,
        kind=EventKind.NIGHT_RESULT,
        payload={"killed_player_id": result.killed_id}
    )
    _check_and_finish_or(game, next_phase=Phase.DAY_DISCUSSION)


def _enter_phase(game:Game, phase: Phase) -> None:
    game.phase = phase
    game.phase_version += 1
    if phase == Phase.NIGHT:
        game.day_number += 1
    duration = rules.DURATIONS.get(phase)
    if duration is not None:
        game.phase_ends_at = timezone.now() + timedelta(seconds=duration)
    else:
        game.phase_ends_at = None
    game.save()
    logger.info("phase entered game=%s phase=%s version=%s", game.code, phase, game.phase_version)
    if phase in PHASE_MESSAGES:
        _post_system_message(game, PHASE_MESSAGES[phase])
    game_id = game.id
    version = game.phase_version
    ends_at = game.phase_ends_at
    code = game.code
    transaction.on_commit(lambda: schedule_phase_timer(game_id, version, ends_at))
    transaction.on_commit(lambda: notify_state_changed(code))


def start_game(*, code: str, user: User) -> Game:
    with transaction.atomic():
        game = _lock_game(code)
        if game.host_id != user.id:
            raise NotHost()
        if game.phase != Phase.LOBBY:
            raise GameAlreadyStarted()
        players = list(game.players.order_by("seat"))
        if len(players) < rules.MIN_PLAYERS:
            raise NotEnoughPlayers()
        roles = rules.assign_roles([p.id for p in players])
        for p in players:
            p.role = roles[p.id]
        Player.objects.bulk_update(players, ["role"])
        game.started_at = timezone.now()
        game.save(update_fields=["started_at"])
        GameEvent.objects.create(
            game=game,
            day_number=game.day_number,
            kind=EventKind.GAME_STARTED,
            payload={"players": len(players)}
        )
        _post_system_message(game, "The game is started")
        _enter_phase(game, Phase.NIGHT)
        logger.info("game started game=%s user=%s players=%s", game.code, user.id, len(players))
        return game


def submit_night_action(*, code: str, user: User, target_player_id: int) -> None:
    with transaction.atomic():
        game = _lock_game(code)
        player = _get_player(game, user.id)
        if game.phase != Phase.NIGHT:
            raise WrongPhase()
        if  not player.is_alive:
            raise PlayerDead()
        kind = Role(player.role).night_action
        if kind is None:
            raise NoNightAction()
        target = Player.objects.filter(game=game, pk=target_player_id, is_alive=True).first()
        if target is None:
            raise InvalidTarget()
        if kind == ActionKind.KILL:
            if target.role == Role.MAFIA:
                raise InvalidTarget()
        elif kind == ActionKind.CHECK:
            if target.id == player.id:
                raise InvalidTarget()
        elif kind == ActionKind.HEAL:
            last_heal_target_id = (
                NightAction.objects.filter(game=game, day_number=game.day_number - 1, kind=ActionKind.HEAL).values_list("target_id", flat=True).first()
            )
            if not rules.can_heal(target.id, last_heal_target_id):
                raise InvalidTarget()
        if NightAction.objects.filter(game=game, day_number=game.day_number, actor=player).exists():
            raise AlreadyActed()
        try:
            with transaction.atomic():
                NightAction.objects.create(
                    game=game,
                    day_number=game.day_number,
                    actor=player,
                    kind=kind,
                    target=target
                )
        except IntegrityError:
            raise AlreadyActed() from None
        logger.info("night action submitted game=%s user=%s", game.code, user.id)
        acted = set(NightAction.objects.filter(game=game, day_number=game.day_number).values_list("actor_id", flat=True))
        if rules.required_night_actors(_alive_roles(game)) <= acted:
            _finish_night(game)
        else:
            code_ = game.code
            transaction.on_commit(lambda: notify_state_changed(code_))


def _finish_voting(game: Game) -> None:
    alive_ids = list(game.players.filter(is_alive=True).values_list("id", flat=True))
    cast = dict(
        Vote.objects.filter(game=game, day_number=game.day_number).values_list("voter_id", "target_id")
    )
    votes = {pid: cast.get(pid) for pid in alive_ids}
    eliminated_id = rules.resolve_vote(votes)
    if eliminated_id is not None:
        victim = Player.objects.get(pk=eliminated_id, game=game)
        _kill(victim, game.day_number, cause="VOTED")
    tally = Counter(t for t in votes.values() if t is not None)
    GameEvent.objects.create(
        game=game,
        day_number=game.day_number,
        kind=EventKind.VOTE_RESULT,
        payload={
            "eliminated_player_id": eliminated_id,
            "tally": {str(t): c for t, c in tally.items()}
        }
    )
    _check_and_finish_or(game, next_phase=Phase.NIGHT)


def submit_vote(*, code: str, user: User, target_player_id: int | None) -> None:
    with transaction.atomic():
        game = _lock_game(code)
        player = _get_player(game, user.id)
        if game.phase != Phase.DAY_VOTING:
            raise WrongPhase()
        if not player.is_alive:
            raise PlayerDead()
        target = None
        if target_player_id is not None:
            target = Player.objects.filter(game=game, pk=target_player_id, is_alive=True).first()
            if target is None or target.id == player.id:
                raise InvalidTarget()
        if Vote.objects.filter(game=game, day_number=game.day_number, voter=player).exists():
            raise AlreadyActed()
        try:
            with transaction.atomic():
                Vote.objects.create(
                    game=game,
                    day_number=game.day_number,
                    voter=player,
                    target=target
                )
        except IntegrityError:
            raise AlreadyActed()
        logger.info("vote submitted game=%s user=%s", game.code, user.id)
        voted = Vote.objects.filter(game=game, day_number=game.day_number).count()
        if voted >= game.players.filter(is_alive=True).count():
            _finish_voting(game)
        else:
            _code = game.code
            transaction.on_commit(lambda: notify_state_changed(_code))


def advance_phase(*, game_id: int, expected_version: int) -> bool:
    with transaction.atomic():
        game = _lock_game_by_id(game_id)
        if game is None:
            return False
        if game.phase_version != expected_version or game.phase_version == Phase.LOBBY or game.phase_version == Phase.FINISHED:
            return False
        if game.phase_ends_at is not None:
            if game.phase_ends_at - timezone.now() > timedelta(seconds=2):
                return False
        if game.phase == Phase.NIGHT:
            _finish_night(game)
        elif game.phase == Phase.DAY_DISCUSSION:
            _enter_phase(game, Phase.DAY_VOTING)
        elif game.phase == Phase.DAY_VOTING:
            _finish_voting(game)
        return True


def _rate_limit(user_id: int) -> None:
    key = f"chat:rl:{user_id}"
    cache.add(key, 0, timeout=CHAT_RATE_WINDOW)
    try:
        count = cache.incr(key)
    except ValueError:
        cache.add(key, 1, timeout=CHAT_RATE_WINDOW)
        count = 1
    if count > CHAT_RATE_LIMIT:
        raise RateLimited("Not so fast")


def post_chat_message(*, code: str, user: User, channel: str, text: str) -> ChatMessage:
    text = " ".join(text.split())
    if not text:
        raise InvalidMessage("Blank Message")
    if len(text) > MAX_CHAT_LEN:
        raise InvalidMessage("Too long message")
    try: 
        channel_enum = ChatChannel(channel)
    except ValueError:
        raise InvalidMessage() from None
    with transaction.atomic():
        game = Game.objects.filter(code=code.upper().strip()).first()
        if game is None:
            raise GameNotFound()
        player = _get_player(game, user.id)
        role = Role(player.role) if player.role else None
        if not rules.can_write(channel_enum, Phase(game.phase), role, player.is_alive):
            raise ChatForbidden()
        _rate_limit(user.id)
        message = ChatMessage.objects.create(game=game, author=player, channel=channel_enum, text=text)
        game_code = game.code
        message_id = message.id
        transaction.on_commit(lambda: notify_chat(game_code, channel_enum.value, message_id))
    return message


def _post_system_message(game: Game, text: str) -> None:
    message = ChatMessage.objects.create(game=game, author=None, channel=ChatChannel.PUBLIC, text=text)
    code = game.code
    message_id = message.id
    transaction.on_commit(lambda: notify_chat(code, ChatChannel.PUBLIC.value, message_id))
