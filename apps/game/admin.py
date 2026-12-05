from django.contrib import admin
from .models import Game, Player, NightAction, Vote, ChatMessage, GameEvent


@admin.register(Game)
class GameAdmin(admin.ModelAdmin):
    list_display = ("code", "host", "phase", "day_number", "phase_version", "winner", "created_at")
    list_filter = ("phase",)
    search_fields = ("code",)


@admin.register(Player)
class PlayerAdmin(admin.ModelAdmin):
    list_display = ("user", "game", "seat", "role", "is_alive")
    list_filter = ("game__phase", "role", "is_alive")
    raw_id_fields = ("game", "user")


@admin.register(NightAction)
class NightActionAdmin(admin.ModelAdmin):
    list_display = ("game", "day_number", "actor", "kind", "target")
    list_filter = ("game__phase", "kind")


@admin.register(Vote)
class VoteAdmin(admin.ModelAdmin):
    list_display = ("game", "day_number", "voter", "target")
    list_filter = ("game__phase",)


@admin.register(ChatMessage)
class ChatMessageAdmin(admin.ModelAdmin):
    list_display = ("game", "channel", "author", "text", "created_at")
    list_filter = ("game__phase", "channel")


@admin.register(GameEvent)
class GameEventAdmin(admin.ModelAdmin):
    list_display = ("game", "day_number", "kind", "created_at")
    list_filter = ("game__phase", "kind")
