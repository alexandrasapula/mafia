from django.contrib.auth.forms import UserCreationForm
from .models import User


class RegistrForm(UserCreationForm):
    class Meta(UserCreationForm.Meta):
        model = User
        fields = ("username", "display_name")
