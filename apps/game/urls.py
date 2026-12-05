from django.urls import path
from . import views


app_name = "game"

urlpatterns = [
    path("<str:code>/", views.room, name="room"),
    path("<str:code>/join/", views.join, name="join"),
]