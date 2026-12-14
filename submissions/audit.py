"""Append-only audit log. Rows are never updated or deleted (docs/state-machine.md)."""

from django.db import models

from .states import ActorType, State

_SECRET_HINTS = ("token", "secret", "password", "credential", "api_key", "apikey", "bearer")


class AuditLogImmutable(Exception):
    pass


class SecretInAuditDetails(ValueError):
    pass


def _check_no_secrets(value, path="details"):
    if isinstance(value, dict):
        for key, inner in value.items():
            if any(h in str(key).lower() for h in _SECRET_HINTS):
                raise SecretInAuditDetails(f"{path}.{key} looks like a secret")
            _check_no_secrets(inner, f"{path}.{key}")
    elif isinstance(value, list | tuple):
        for inner in value:
            _check_no_secrets(inner, path)


class AuditQuerySet(models.QuerySet):
    # shortcut: blocks ORM paths only, not raw SQL. Upgrade to a PostgreSQL trigger or
    # revoking UPDATE/DELETE from the app role when deployment (issue #10) is designed.
    def update(self, **kwargs):
        raise AuditLogImmutable("audit events cannot be updated")

    def delete(self):
        raise AuditLogImmutable("audit events cannot be deleted")

    def bulk_update(self, *args, **kwargs):
        raise AuditLogImmutable("audit events cannot be updated")


class AuditEvent(models.Model):
    submission = models.ForeignKey(
        "submissions.Submission", on_delete=models.PROTECT, related_name="audit_events"
    )
    timestamp = models.DateTimeField(auto_now_add=True)
    actor_type = models.CharField(max_length=20, choices=ActorType.choices)
    actor_id = models.CharField(max_length=100)
    action = models.CharField(max_length=50)
    from_state = models.CharField(max_length=20, choices=State.choices)
    to_state = models.CharField(max_length=20, choices=State.choices)
    fingerprint = models.CharField(max_length=64, blank=True)
    details = models.JSONField(default=dict, blank=True)
    request_id = models.CharField(max_length=100, blank=True)

    objects = AuditQuerySet.as_manager()

    class Meta:
        ordering = ["pk"]
        indexes = [models.Index(fields=["submission", "id"])]

    def __str__(self):
        return f"{self.action} {self.from_state}->{self.to_state} on {self.submission_id}"

    def save(self, *args, **kwargs):
        if self.pk is not None or not self._state.adding:
            raise AuditLogImmutable("audit events cannot be updated")
        _check_no_secrets(self.details)
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise AuditLogImmutable("audit events cannot be deleted")
