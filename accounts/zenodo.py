"""Zenodo connection services (issue #22). Views and the archival step call these.

The token is accepted once, encrypted, and decrypted only by `token_for_archival`, which the
archival step calls. Nothing here logs, returns or audits the token or any part of it.
"""

from django.conf import settings
from django.core.exceptions import ImproperlyConfigured
from django.db import transaction

from submissions.states import Actor, ActorType

from .audit import AccountAuditEvent
from .credentials import Secret, decrypt, encrypt
from .zenodo_models import ZenodoConnection, ZenodoTarget

PROVIDER = "zenodo"
MAX_TOKEN_LENGTH = 200


class InvalidToken(ValueError):
    """The pasted token is empty, too long or contains whitespace. Never echoes the value."""


class NotConnected(Exception):
    """No usable Zenodo connection for this target."""


def configured_target() -> str:
    """The Zenodo server this deployment archives to. Sandbox unless set otherwise."""
    target = settings.ZENODO_TARGET
    if target not in ZenodoTarget.values:
        raise ImproperlyConfigured("HFX_ZENODO_TARGET must be 'sandbox' or 'production'")
    return target


def _audit(user, actor: Actor, action: str, **details):
    AccountAuditEvent.objects.create(
        target_id=user.pk,
        actor_type=actor.type,
        actor_id=actor.id,
        action=action,
        details={"provider": PROVIDER, **details},
    )


def _own(user, actor: Actor):
    # Only the account holder manages the connection, never an agent or another account.
    if actor.type != ActorType.RESEARCHER or actor.id != str(user.pk):
        raise PermissionError("only the account holder manages a Zenodo connection")


@transaction.atomic
def connect(user, actor: Actor, token: str) -> ZenodoConnection:
    """Store (or replace) the researcher's token for the configured target, encrypted."""
    _own(user, actor)
    token = (token or "").strip()
    if not token or len(token) > MAX_TOKEN_LENGTH or any(c.isspace() for c in token):
        raise InvalidToken("not a valid Zenodo token")
    target = configured_target()
    blob, key_id = encrypt(Secret(token), owner_id=user.pk, provider=PROVIDER)
    conn, _ = ZenodoConnection.objects.update_or_create(
        user=user, defaults={"target": target, "ciphertext": blob, "key_id": key_id, "valid": True}
    )
    _audit(user, actor, "credential_connected", key_id=key_id, target=target)
    return conn


@transaction.atomic
def disconnect(user, actor: Actor) -> bool:
    """Delete the ciphertext. Zenodo has no API to revoke a personal token, so the researcher
    revokes it at zenodo.org (docs/secrets-policy.md)."""
    _own(user, actor)
    deleted, _ = ZenodoConnection.objects.filter(user=user).delete()
    if deleted:
        _audit(user, actor, "credential_deleted")
    return bool(deleted)


def status(user) -> dict:
    """What a settings page may show: never the token."""
    conn = ZenodoConnection.objects.filter(user=user).first()
    if conn is None:
        return {"connected": False}
    return {"connected": True, "target": conn.target, "valid": conn.valid}


@transaction.atomic
def mark_invalid(user, actor: Actor) -> None:
    """Zenodo rejected the token. It is not retried until the researcher pastes a new one."""
    updated = ZenodoConnection.objects.filter(user=user, valid=True).update(valid=False)
    if updated:
        _audit(user, actor, "credential_invalid")


def token_for_archival(user, actor: Actor) -> Secret:
    """Decrypt the owner's token for the configured target. System actor only."""
    if actor.type != ActorType.SYSTEM:
        raise PermissionError("only the system uses a stored Zenodo token")
    conn = ZenodoConnection.objects.filter(user=user).first()
    if conn is None:
        raise NotConnected("the submission owner has not connected Zenodo")
    if not conn.valid:
        raise NotConnected("the stored Zenodo token was rejected; paste a new one")
    if conn.target != configured_target():
        raise NotConnected(f"the stored token is for {conn.target}, not the configured target")
    secret = decrypt(conn.ciphertext, conn.key_id, owner_id=user.pk, provider=PROVIDER)
    _audit(user, actor, "credential_used", key_id=conn.key_id, target=conn.target)
    return secret
