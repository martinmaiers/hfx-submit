from django.conf import settings
from django.db import models

from .audit import AccountAuditEvent  # noqa: F401  (registers the model)
from .token_models import ApiToken  # noqa: F401  (registers the model)
from .zenodo_models import ZenodoConnection  # noqa: F401  (registers the model)


class Role(models.TextChoices):
    """Stored account roles. Agent access is a token type tied to a researcher, not a role."""

    RESEARCHER = "researcher"
    CURATOR = "curator"
    ADMINISTRATOR = "administrator"


class Profile(models.Model):
    """ORCID identity and onboarding state. The ORCID iD is the account key, not email."""

    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    orcid = models.CharField(max_length=19, unique=True)
    display_name = models.CharField(max_length=200, blank=True)
    email = models.EmailField(blank=True)
    role = models.CharField(max_length=20, choices=Role.choices, default=Role.RESEARCHER)
    onboarded = models.BooleanField(default=False)

    def __str__(self):
        return self.orcid
