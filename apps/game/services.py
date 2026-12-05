import secrets
from  django.db import IntegrityError, transaction
from apps.accounts.models import User
from .enums import Phase
from .exceptions import AlreadyInActiveGame, GameNotFound, GameAlreadyStarted, GameFull, NotInGame
from .models import Game, Player, GameEvent, EventKind
from django.db.models import Max


CODE_ALPHABET = "ABCDEFGHJKLMNPQRSTUWXYZ23456789"
CODE_ATTEMPTS = 5
MAX_PLAYERS = 12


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
    return game


def notify_state_changed(code: str) -> None:
    # TODO
    pass


def join_game(*, code:str, user: User) -> Player:
    with transaction.atomic():
        game = Game.objects.select_for_update().filter(code=code.upper().strip()).first()
        if game is None:
            raise GameNotFound
        existing = Player.objects.filter(game=game, user=user).first()
        if existing is not None:
            return existing
        if game.phase != Phase.LOBBY:
            raise GameAlreadyStarted
        if game.players.count() >= MAX_PLAYERS:
            raise GameFull
        in_other_game = (
            Player.objects.filter(user=user).exclude(game__phase=Phase.FINISHED).exists()
        )
        if in_other_game:
            raise AlreadyInActiveGame
        seat = (game.players.aggregate(m=Max("seat"))["m"] or 0) + 1
        player = Player.objects.create(game=game, user=user, seat=seat)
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
        game = Game.objects.select_for_update().filter(code=code.upper().strip()).first()
        if game is None:
            raise GameNotFound
        player = Player.objects.filter(game=game, user=user).first()
        if player is None:
            raise NotInGame
        if game.phase != Phase.LOBBY:
            return
        player.delete()
        earliest = game.players.select_related("user").order_by("joined_at", "id").first()
        if earliest is None:
            game.delete()
            return
        if game.host_id == user.id:
            game.host = earliest.user
            game.save(update_fields=["host"])
