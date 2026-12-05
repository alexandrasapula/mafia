from django.db import models


class Phase(models.TextChoices):
    LOBBY = "lobby", "Lobby"
    NIGHT = "night", "Night"
    DAY_DISCUSSION = "day_discussion", "Day Discussion"
    DAY_VOTING = "day_voting", "Day Voting"
    FINISHED = "finished", "Finished"


class Team(models.TextChoices):
    CIVILIANS = "civilians", "Civilians"
    MAFIA = "mafia", "Mafia"


class ActionKind(models.TextChoices):
    KILL = "kill", "Kill"
    HEAL = "heal", "Heal"
    CHECK = "check", "Check"


class Role(models.TextChoices):
    CIVILIAN = "civilian", "Civilian"
    MAFIA = "mafia", "Mafia"
    DOCTOR = "doctor", "Doctor"
    COMMISAR = "commisar", "Commisar"

    @property
    def team(self):
        return Team.MAFIA if self == Role.MAFIA else Team.CIVILIANS

    @property
    def night_action(self):
        return {
            Role.MAFIA: ActionKind.KILL,
            Role.DOCTOR: ActionKind.HEAL,
            Role.COMMISAR: ActionKind.CHECK,
        }.get(self)


class ChatChannel(models.TextChoices):
    PUBLIC = "public", "Public"
    MAFIA = "mafia", "Mafia"
    DEAD = "dead", "Dead"


class EventKind(models.TextChoices):
    PLAYER_JOINED = "player_joined", "Player joined"
    GAME_STARTED = "game_started", "Game started"
    NIGHT_RESULT = "night_result", "Night result"
    VOTE_RESULT = "vote_result", "Vote result"
    GAME_OVER = "game_over", "Game over"
