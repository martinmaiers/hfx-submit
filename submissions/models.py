import hashlib
import json

from django.conf import settings
from django.db import models

from .audit import AuditEvent  # noqa: F401  (registers the model)
from .states import State


class Submission(models.Model):
    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="submissions"
    )
    previous_version = models.ForeignKey(
        "self", null=True, blank=True, on_delete=models.PROTECT, related_name="next_versions"
    )
    state = models.CharField(max_length=20, choices=State.choices, default=State.DRAFT)
    # HFX metadata document. Frequency data is referenced, never stored.
    metadata = models.JSONField(default=dict, blank=True)
    data_reference = models.URLField(max_length=2000, blank=True)
    # SHA-256 and MD5 of the referenced data files, as a list of {"name", "sha256", "md5"}.
    data_hashes = models.JSONField(default=list, blank=True)
    license = models.CharField(max_length=100, blank=True)
    validation_issues = models.JSONField(default=list, blank=True)
    # Researcher authorization and curator approval, both bound to a content fingerprint.
    authorized_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    authorized_at = models.DateTimeField(null=True, blank=True)
    authorized_license = models.CharField(max_length=100, blank=True)
    authorized_fingerprint = models.CharField(max_length=64, blank=True)
    approved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    approved_at = models.DateTimeField(null=True, blank=True)
    approved_fingerprint = models.CharField(max_length=64, blank=True)
    # System step progress (for example the Zenodo deposition id) and failure bookkeeping.
    step_progress = models.JSONField(default=dict, blank=True)
    last_error = models.TextField(blank=True)
    attempt_count = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"Submission {self.pk} ({self.state})"

    def fingerprint(self) -> str:
        """SHA-256 over the HFX metadata, data hashes and chosen license."""
        payload = {
            "metadata": self.metadata,
            "data_hashes": self.data_hashes,
            "license": self.license,
        }
        canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
        return hashlib.sha256(canonical.encode("utf-8")).hexdigest()

    def clear_authorization(self):
        self.authorized_by = None
        self.authorized_at = None
        self.authorized_license = ""
        self.authorized_fingerprint = ""
        self.approved_by = None
        self.approved_at = None
        self.approved_fingerprint = ""
