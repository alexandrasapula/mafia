from .enums import Role, Team, Phase, ChatChannel
import random
from collections.abc import Sequence, Mapping
from collections import Counter
from dataclasses import dataclass


MIN_PLAYERS = 5
MAX_PLAYERS = 12
_SPECIAL_ROLES = {
    5: (1, 1, 1),
    6: (1, 1, 1),
    7: (2, 1, 1),
    8: (2, 1, 1),
    9: (2, 1, 1),
    10: (3, 1, 1),
    11: (3, 1, 1),
    12: (3, 1, 1),
}


def role_counts(n_players: int) -> dict[Role, int]:
    if not MIN_PLAYERS <= n_players <= MAX_PLAYERS:
        raise ValueError(
            f"n_players must be between {MIN_PLAYERS} and {MAX_PLAYERS}, got {n_players}"
        )

    mafia, doctor, commissar = _SPECIAL_ROLES[n_players]
    return {
        Role.MAFIA: mafia,
        Role.DOCTOR: doctor,
        Role.COMMISSAR: commissar,
        Role.CIVILIAN: n_players - mafia - doctor - commissar,
    }


def assign_roles(player_ids: Sequence[int], rng: random.Random | None = None) -> dict[int, Role]:
    if len(set(player_ids)) != len(player_ids):
        raise ValueError("player_ids must not contain duplicates")
    counts = role_counts(len(player_ids))
    roles = [role for role, count in counts.items() for _ in range(count)]
    if rng is None:
        rng = random.SystemRandom()
    rng.shuffle(roles)
    return dict(zip(player_ids, roles))


@dataclass(frozen=True)
class NightResult:
    killed_id: int | None
    attempted_id: int | None
    saved: bool


def resolve_night(mafia_votes: Mapping[int, int], heal_target: int | None) -> NightResult:
    attempted_id = None
    if mafia_votes:
        ranked = Counter(mafia_votes.values()).most_common()
        top_count = ranked[0][1]
        leaders = [target for target, count in ranked if count == top_count]
        if len(leaders) == 1:
            attempted_id = leaders[0]
    if attempted_id is None:
        return NightResult(killed_id=None, attempted_id=None, saved=False)
    if attempted_id == heal_target:
        return NightResult(killed_id=None, attempted_id=attempted_id, saved=True)
    return NightResult(killed_id=attempted_id, attempted_id=attempted_id, saved=False)


def resolve_check(target_role: Role) -> bool:
    return target_role.team == Team.MAFIA


def can_heal(target_id: int, last_heal_target_id: int | None) -> bool:
    if target_id == last_heal_target_id:
        return False
    return True


def resolve_vote(votes: Mapping[int, int | None]) -> int | None:
    counts = Counter(target for target in votes.values() if target is not None)
    if not counts:
        return None
    ranked = counts.most_common(2)
    if len(ranked) > 1 and ranked[0][1] == ranked[1][1]:
        return None
    return ranked[0][0]


def check_winner(alive_roles: Mapping[int, Role]) -> Team | None:
    if not alive_roles:
        raise ValueError("alive_roles must not be empty")
    mafia = sum(1 for role in alive_roles.values() if role == Role.MAFIA)
    others = len(alive_roles) - mafia
    if mafia == 0:
        return Team.CIVILIANS
    if mafia >= others:
        return Team.MAFIA
    return None


DURATIONS = {
    Phase.NIGHT: 45,
    Phase.DAY_DISCUSSION: 100,
    Phase.DAY_VOTING: 45
}


_NEXT_PHASE = {
    Phase.NIGHT: Phase.DAY_DISCUSSION,
    Phase.DAY_DISCUSSION: Phase.DAY_VOTING,
    Phase.DAY_VOTING: Phase.NIGHT,
}


def next_phase(current: Phase) -> Phase:
    try:
        return _NEXT_PHASE[current]
    except KeyError:
        raise ValueError(f"no  next phase from {current!r}") from None


def required_night_actors(alive_roles: Mapping[int, Role]) -> set[int]:
    return {pid for pid, role in alive_roles.items() if role.night_action is not None}


def can_write(channel: ChatChannel, phase: Phase, role: Role | None, is_alive: bool) -> bool:
    if channel == ChatChannel.PUBLIC:
        if phase in (Phase.LOBBY, Phase.FINISHED):
            return True
        if phase == Phase.DAY_DISCUSSION:
            return is_alive
        return False
    if channel == ChatChannel.MAFIA:
        return phase == Phase.NIGHT and is_alive and role == Role.MAFIA
    if channel == ChatChannel.DEAD:
        return not is_alive and phase in (Phase.NIGHT, Phase.DAY_DISCUSSION, Phase.DAY_VOTING)
    return False


def can_read(channel: ChatChannel, role: Role | None, is_alive: bool, phase: Phase) -> bool:
    if channel == ChatChannel.PUBLIC:
        return True
    if channel == ChatChannel.MAFIA:
        return role == Role.MAFIA
    if channel == ChatChannel.DEAD:
        return phase == Phase.FINISHED or not is_alive
    return False
