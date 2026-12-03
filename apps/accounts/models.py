from django.db import models
from django.contrib.auth.models import AbstractUser


class User(AbstractUser):
    display_name = models.CharField(max_length=24)

    @property
    def label(self):
        return self.display_name or self.username
