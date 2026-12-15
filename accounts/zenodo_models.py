"""A researcher's Zenodo connection: a personal access token, encrypted at rest (ADR 0008)."""

from django.conf import settings
from django.db import models


class ZenodoTarget(models.TextChoices):
    SANDBOX = "sandbox"
    PRODUCTION = "production"


class ZenodoConnection(models.Model):
    """At most one per researcher. The token is bound to the Zenodo target it was issued for."""

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="zenodo_connection"
    )
    target = models.CharField(max_length=20, choices=ZenodoTarget.choices)
    # nonce + AES-GCM ciphertext (accounts.credentials). Never exposed by serializers or forms.
    ciphertext = models.BinaryField()
    key_id = models.CharField(max_length=50)
    # False after Zenodo rejected the token (401/403). The researcher must paste a new one.
    valid = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"Zenodo {self.target} connection for user {self.user_id}"
