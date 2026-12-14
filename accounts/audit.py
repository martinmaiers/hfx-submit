"""Append-only audit log for account changes (role grants and revocations).

Same guarantees as submissions.audit.AuditEvent: no updates or deletes through the ORM, and
details are rejected when a key looks like a secret.
"""

from django.conf import settings
from django.db import models

from submissions.audit import AuditLogImmutable, AuditQuerySet, _check_no_secrets
from submissions.states import ActorType


class AccountAuditEvent(models.Model):
    target = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="account_audit_events"
    )
    timestamp = models.DateTimeField(auto_now_add=True)
    actor_type = models.CharField(max_length=20, choices=ActorType.choices)
    actor_id = models.CharField(max_length=100)
    action = models.CharField(max_length=50)
    details = models.JSONField(default=dict, blank=True)
    request_id = models.CharField(max_length=100, blank=True)

    objects = AuditQuerySet.as_manager()

    class Meta:
        ordering = ["pk"]
        indexes = [models.Index(fields=["target", "id"])]

    def __str__(self):
        return f"{self.action} on user {self.target_id}"

    def save(self, *args, **kwargs):
        if self.pk is not None or not self._state.adding:
            raise AuditLogImmutable("audit events cannot be updated")
        _check_no_secrets(self.details)
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise AuditLogImmutable("audit events cannot be deleted")
