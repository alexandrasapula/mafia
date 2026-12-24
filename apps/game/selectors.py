from dataclasses import dataclass
from django.utils import timezone
from . import rules
from .enums import ActionKind, ChatChannel, Phase, Role
from .exceptions import GameNotFound, NotInGame
from .models import Game, GameEvent, NightAction, Player, Vote, ChatMessage


REVEAL_ROLE_ON_DEATH = True
EVENTS_LIMIT = 15


@dataclass(frozen=True)
class PlayerCard:
    id: int
    seat: int
    label: str
    is_alive: bool
    role: str | None


@dataclass(frozen=True)
class CheckResult:
    day_number: int
    target_id: int
    is_mafia: bool


@dataclass(frozen=True)
class PlayerView:
    game: Game
    me: Player
    phase: str
    ends_at_ms: int | None
    server_now_ms: int
    players: list[PlayerCard]
    can_act: bool
    targets: list[PlayerCard]
    my_choice: int | None
    mafia_mates: list[PlayerCard]
    check_results: list[CheckResult]
    events: list[GameEvent]
    allowed_chats: list[str]
    readable_chats: list[str]
    voted_count: int
    mafia_choices: dict[int, int]


def _card(p: Player, role: str | None) -> PlayerCard:
    return PlayerCard(id=p.id, seat=p.seat, label=p.user.label, is_alive=p.is_alive, role=role)


def _visible_role(game: Game, me: Player, p: Player) -> str | None:
    if p.id == me.id:
        return p.role
    if game.phase == Phase.FINISHED:
        return p.role
    if not p.is_alive and REVEAL_ROLE_ON_DEATH:
        return p.role
    return None


def _last_heal_target_id(game: Game) -> int | None:
    return (
        NightAction.objects.filter(game=game, day_number=game.day_number - 1, kind=ActionKind.HEAL).values_list("target_id", flat=True).first()
    )


def _night_targets(game: Game, me: Player, kind: str, alive: list[Player]) -> list[Player]:
    if kind == ActionKind.KILL:
        return [p for p in alive if p.role != Role.MAFIA]
    if kind == ActionKind.CHECK:
        return [p for p in alive if p.id != me.id]
    last = _last_heal_target_id(game)
    return [p for p in alive if rules.can_heal(p.id, last)]


def _chats(phase: str, me: Player, is_mafia: bool) -> tuple[list[str], list[str]]:
    readable = [ChatChannel.PUBLIC]
    if is_mafia:
        readable.append(ChatChannel.MAFIA)
    if not me.is_alive:
        readable.append(ChatChannel.DEAD)

    allowed: list[str] = []
    if phase in (Phase.LOBBY, Phase.FINISHED):
        allowed = [ChatChannel.PUBLIC]
    elif not me.is_alive:
        allowed = [ChatChannel.DEAD]
    elif phase == Phase.DAY_DISCUSSION:
        allowed = [ChatChannel.PUBLIC]
    elif phase == Phase.NIGHT and is_mafia:
        allowed = [ChatChannel.MAFIA]
    return allowed, readable


def get_player_view(*, code: str, user_id: int) -> PlayerView:
    game = Game.objects.filter(code=code.upper().strip()).first()
    if game is None:
        raise GameNotFound()
    players = list(game.players.select_related("user").order_by("seat"))
    me = next((p for p in players if p.user_id == user_id), None)
    if me is None:
        raise NotInGame()
    phase = game.phase
    my_role = Role(me.role) if me.role else None
    is_mafia = my_role == Role.MAFIA
    night_kind = my_role.night_action if my_role else None
    alive = [p for p in players if p.is_alive]
    can_act = False
    targets: list[Player] = []
    my_choice = None
    voted_count = 0
    mafia_choices: dict[int, int] = {}
    if phase == Phase.NIGHT:
        action = NightAction.objects.filter(game=game, day_number=game.day_number, actor=me).first()
        my_choice = action.target_id if action else None
        if me.is_alive and night_kind is not None and action is None:
            can_act = True
            targets = _night_targets(game, me, night_kind, alive)
        if is_mafia:
            mafia_choices = dict(
                NightAction.objects.filter(game=game, day_number=game.day_number, kind=ActionKind.KILL).values_list("actor_id", "target_id")
            )
    elif phase == Phase.DAY_VOTING:
        votes = Vote.objects.filter(game=game, day_number=game.day_number)
        voted_count = votes.count()
        my_vote = votes.filter(voter=me).first()
        my_choice = my_vote.target_id if my_vote else None
        if me.is_alive and my_vote is None:
            can_act = True
            targets = [p for p in alive if p.id != me.id]
    mafia_mates = []
    if is_mafia:
        mafia_mates = [
            _card(p, p.role) for p in players if p.role == Role.MAFIA and p.id != me.id
        ]
    check_results = []
    if my_role == Role.COMMISAR:
        checks = (
            NightAction.objects.filter(game=game, actor=me, kind=ActionKind.CHECK).select_related("target").order_by("day_number")
        )
        check_results = [
            CheckResult(
                day_number=a.day_number,
                target_id=a.target_id,
                is_mafia=rules.resolve_check(Role(a.target.role)),
            )
            for a in checks
        ]
    events = list(game.events.order_by("-id")[:EVENTS_LIMIT])[::-1]
    allowed, readable = _chats(phase, me, is_mafia)
    ends_at_ms = int(game.phase_ends_at.timestamp() * 1000) if game.phase_ends_at else None
    return PlayerView(
        game=game,
        me=me,
        phase=phase,
        ends_at_ms=ends_at_ms,
        server_now_ms=int(timezone.now().timestamp() * 1000),
        players=[_card(p, _visible_role(game, me, p)) for p in players],
        can_act=can_act,
        targets=[_card(p, _visible_role(game, me, p)) for p in targets],
        my_choice=my_choice,
        mafia_mates=mafia_mates,
        check_results=check_results,
        events=events,
        allowed_chats=allowed,
        readable_chats=readable,
        voted_count=voted_count,
        mafia_choices=mafia_choices,
    )


def get_chat_history(game: Game, player: Player, limit: int = 50) -> list[ChatMessage]:
    role = Role(player.role) if player.role else None
    phase = Phase(game.phase)
    readable = [
        ch.value for ch in ChatChannel if rules.can_read(ch, role, player.is_alive, phase)
    ]
    messages = (
        game.messages.filter(channel__in=readable).select_related("author__user").order_by("-id")[:limit]
    )
    return list(messages)[::-1]


def get_player_or_none(code: str, user_id: int) -> Player | None:
    game = Game.objects.filter(code=code.upper().strip()).first()
    if game is None:
        raise GameNotFound()
    return Player.objects.filter(game=game, user_id=user_id).first()
