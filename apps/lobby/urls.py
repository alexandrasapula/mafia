from django.urls import path
from . import views


app_name = "lobby"

urlpatterns = [
    path("", views.game_list, name="list"),
    path("create/", views.create_game_view, name="create"),
]
