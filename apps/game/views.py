from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.decorators import login_required
from django.views.decorators.http import require_GET, require_POST
from .models import Game, Player
from .enums import Phase
from django.http import HttpResponseForbidden
from .services import join_game
from .exceptions import GameError
from django.contrib import messages


@login_required
@require_GET
def room(request, code):
    game = get_object_or_404(Game, code=code.upper().strip())
    player = Player.objects.filter(game=game, user=request.user).first()
    if player is not None:
        return render(request, "game/room.html", {"game": game, "player": player})
    if game.phase == Phase.LOBBY:
        return render(request, "game/join.html", {"game": game})
    return HttpResponseForbidden("The game was started")


@login_required
@require_POST
def join(request, code):
    try:
        join_game(code=code, user=request.user)
    except GameError as e:
        messages.error(request, e.message)
        return redirect("lobby:list")
    return redirect("game:room", code=code.upper().strip())
