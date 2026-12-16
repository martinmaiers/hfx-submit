"""A researcher's Zenodo connection, encrypted at rest (ADR 0008).

Two ways to connect: Zenodo OAuth (issue #23), or a pasted personal access token (issue #22) as
the fallback. Either way the researcher's own Zenodo account owns every deposit.
"""

from django.conf import settings
from django.db import models
from django.utils import timezone


class ZenodoTarget(models.TextChoices):
    SANDBOX = "sandbox"
    PRODUCTION = "production"


class ConnectionMethod(models.TextChoices):
    TOKEN = "token", "Personal access token"
    OAUTH = "oauth", "Zenodo OAuth"


# Refresh this long before the stated expiry so a step never starts with a token about to die.
REFRESH_SKEW_SECONDS = 120


class ZenodoConnection(models.Model):
    """At most one per researcher. The credential is bound to the Zenodo target that issued it."""

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="zenodo_connection"
    )
    target = models.CharField(max_length=20, choices=ZenodoTarget.choices)
    method = models.CharField(
        max_length=10, choices=ConnectionMethod.choices, default=ConnectionMethod.TOKEN
    )
    # nonce + AES-GCM ciphertext (accounts.credentials) of the access token or personal token.
    # Never exposed by serializers or forms.
    ciphertext = models.BinaryField()
    key_id = models.CharField(max_length=50)
    # OAuth only: the refresh token, encrypted under its own provider label so a copy of one
    # ciphertext into the other column does not decrypt.
    refresh_ciphertext = models.BinaryField(null=True, blank=True)
    refresh_key_id = models.CharField(max_length=50, blank=True)
    # OAuth only: when the access token stops working, and the scopes Zenodo granted.
    expires_at = models.DateTimeField(null=True, blank=True)
    scope = models.CharField(max_length=200, blank=True)
    refreshed_at = models.DateTimeField(null=True, blank=True)
    # False after Zenodo rejected the credential (401/403, or a refused refresh). The researcher
    # must connect again.
    valid = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"Zenodo {self.target} connection for user {self.user_id}"

    @property
    def is_oauth(self) -> bool:
        return self.method == ConnectionMethod.OAUTH

    def needs_refresh(self, now=None) -> bool:
        """True for an OAuth access token that has expired or is about to."""
        if not self.is_oauth or self.expires_at is None:
            return False
        now = now or timezone.now()
        return (self.expires_at - now).total_seconds() <= REFRESH_SKEW_SECONDS
