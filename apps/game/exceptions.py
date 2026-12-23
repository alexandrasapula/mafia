class GameError(Exception):
    code: str = "game_error"
    message: str = "Game error"


class GameNotFound(GameError):
    code = "game_not_found"
    message = "Game with this code not found"


class GameFull(GameError):
    code = "game_full"
    message = "In this game already 12 players"


class GameAlreadyStarted(GameError):
    code = "game_already_started"
    message = "Game already started, you cannot enter in it"


class AlreadyInActiveGame(GameError):
    code = "already_in_active_game"
    message = "You already in active game"


class NotInGame(GameError):
    code = "not_in_game"
    message = "You are not member of this game"


class NotHost(GameError):
    code = "not_host"
    message = "Start the game can only her host"


class NotEnoughPlayers(GameError):
    code = "not_enough_players"
    message = "To start the game there should be at least 5 players"


class WrongPhase(GameError):
    code = "wrong_phase"
    message = "You cannot do this action now"


class PlayerDead(GameError):
    code = "player_dead"
    message = "You are dead, so you cannot do any actions"


class InvalidTarget(GameError):
    code = "invalid_target"
    message = "You cannot choose this target"


class AlreadyActed(GameError):
    code = "already_acted"
    message = "You already made a choice"


class ChatForbidden(GameError):
    code = "chat_forbidden"
    message = "You cannot write in this channels now or yet"


class RateLimited(GameError):
    code = "rate_limited"
    message = "Too ofet. Wait a little"


class NoNightAction(GameError):
    code = "no_night_action"
    message = "Your role dont have night action"


class InvalidMessage(GameError):
    code = "invalid_message"
    message = "Invalid message"
