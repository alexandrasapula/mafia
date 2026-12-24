from django.shortcuts import render, redirect
from django.contrib.auth.decorators import login_required
from django.db.models import Count
from django.views.decorators.http import require_GET, require_POST
from apps.game.enums import Phase
from apps.game.models import Game
from django.contrib import messages
from apps.game.exceptions import GameError
from apps.game.services import create_game


@login_required
@require_GET
def game_list(request):
    games = (
        Game.objects.filter(phase=Phase.LOBBY).annotate(n=Count("players")).select_related("host").order_by("-created_at")[:50]
    )
    templates = "lobby/partials/game_list.html" if request.htmx else "lobby/list.html"
    if request.GET.get("notice") == "closed" and not request.htmx:
        messages.info(request, "The room was deleted by the host")
    return render(request, templates, {"games": games})


@login_required
@require_POST
def create_game_view(request):
    try:
        game = create_game(host=request.user)
    except GameError as e:
        messages.error(request, e.message)
        return redirect("lobby:list")
    return redirect(f"/game/{game.code}/")
