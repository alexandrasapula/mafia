from django.shortcuts import render, redirect
from django.contrib.auth import login
from .forms import RegistrForm


def register(request):
    if request.user.is_authenticated:
        return redirect("lobby:list")
    if request.method == "POST":
        form = RegistrForm(request.POST)
        if form.is_valid():
            user = form.save()
            login(request, user)
            return redirect("lobby:list")
    else:
        form = RegistrForm()
    return render(request, "accounts/register.html", {"form": form})
