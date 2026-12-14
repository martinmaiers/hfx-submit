from django.conf import settings
from django.db import models


class Profile(models.Model):
    """ORCID identity and onboarding state. The ORCID iD is the account key, not email."""

    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    orcid = models.CharField(max_length=19, unique=True)
    display_name = models.CharField(max_length=200, blank=True)
    email = models.EmailField(blank=True)
    onboarded = models.BooleanField(default=False)

    def __str__(self):
        return self.orcid
