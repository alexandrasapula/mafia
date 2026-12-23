from django.db import models
from django.conf import settings
from .enums import Phase, Team, Role, ActionKind, ChatChannel, EventKind
from django.utils import timezone


class Game(models.Model):
    code = models.CharField(max_length=6, unique=True)
    host = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="hosted_games")
    phase = models.CharField(max_length=20, choices=Phase.choices, default=Phase.LOBBY)
    day_number = models.PositiveSmallIntegerField(default=0)
    phase_ends_at = models.DateTimeField(null=True, blank=True)
    phase_version = models.PositiveIntegerField(default=0)
    winner = models.CharField(max_length=20, choices=Team.choices, null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    started_at = models.DateTimeField(null=True, blank=True)
    finished_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        indexes = [models.Index(fields=["phase", "phase_ends_at"], name="game_phase_ends_idx")]


class Player(models.Model):
    game = models.ForeignKey(Game, on_delete=models.CASCADE, related_name="players")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="players")
    role = models.CharField(max_length=20, choices=Role.choices, null=True, blank=True)
    is_alive = models.BooleanField(default=True)
    seat = models.PositiveSmallIntegerField()
    joined_at = models.DateTimeField(default=timezone.now)
    died_on_day = models.PositiveSmallIntegerField(null=True, blank=True)
    death_cause = models.CharField(max_length=20, blank=True, default="")

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["game", "user"], name="uniq_player_game_user"),
            models.UniqueConstraint(fields=["game", "seat"], name="uniq_player_game_seat"),
        ]


class NightAction(models.Model):
    game = models.ForeignKey(Game, on_delete=models.CASCADE, related_name="night_actions")
    day_number = models.PositiveSmallIntegerField()
    actor = models.ForeignKey(Player, on_delete=models.CASCADE, related_name="night_actions")
    kind = models.CharField(max_length=20, choices=ActionKind.choices)
    target = models.ForeignKey(Player, on_delete=models.CASCADE, related_name="night_actions_received")

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["game", "day_number", "actor"], name="uniq_night_action_per_night"),
        ]


class Vote(models.Model):
    game = models.ForeignKey(Game, on_delete=models.CASCADE, related_name="votes")
    day_number = models.PositiveSmallIntegerField()
    voter = models.ForeignKey(Player, on_delete=models.CASCADE, related_name="votes_cast")
    target = models.ForeignKey(Player, null=True, on_delete=models.CASCADE, blank=True, related_name="votes_received")

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["game", "day_number", "voter"], name="uniq_vote_per_day"),
        ]


class ChatMessage(models.Model):
    game = models.ForeignKey(Game, on_delete=models.CASCADE, related_name="messages")
    author = models.ForeignKey(
        Player,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="messages",
    )
    channel = models.CharField(max_length=20, choices=ChatChannel.choices)
    text = models.CharField(max_length=300)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        indexes = [
            models.Index(fields=["game", "channel", "id"], name="chat_game_channel_id_idx"),
        ]


class GameEvent(models.Model):
    game = models.ForeignKey(Game, on_delete=models.CASCADE, related_name="events")
    day_number = models.PositiveSmallIntegerField()
    kind = models.CharField(max_length=20, choices=EventKind.choices)
    payload = models.JSONField(default=dict)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["id"]
