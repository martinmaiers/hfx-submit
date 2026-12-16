"""Zenodo connection services (issues #22 and #23). Views and the archival step call these.

A researcher connects either through Zenodo OAuth (`connect_oauth`, the default) or by pasting a
personal access token (`connect`, the fallback). Credentials are accepted once, encrypted, and
decrypted only by `token_for_archival`, which the archival step calls. For an OAuth connection
that call also refreshes an expired access token. Nothing here logs, returns or audits a token,
a refresh token or any part of one.
"""

from datetime import timedelta

from django.conf import settings
from django.core.exceptions import ImproperlyConfigured
from django.db import transaction
from django.utils import timezone

from integrations import zenodo_oauth
from submissions.states import Actor, ActorType

from .audit import AccountAuditEvent
from .credentials import Secret, decrypt, encrypt
from .zenodo_models import ConnectionMethod, ZenodoConnection, ZenodoTarget

PROVIDER = "zenodo"
# A separate label binds the refresh token's ciphertext apart from the access token's.
REFRESH_PROVIDER = "zenodo-refresh"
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


def oauth_client():
    return zenodo_oauth.get_client(configured_target())


def oauth_available() -> bool:
    """True when this deployment has a Zenodo OAuth application for the configured target."""
    return oauth_client().configured


def _audit(user, actor: Actor, action: str, **details):
    AccountAuditEvent.objects.create(
        target_id=user.pk,
        actor_type=actor.type,
        actor_id=actor.id,
        action=action,
        details={"provider": PROVIDER, **details},
    )


def record_oauth_event(user, actor: Actor, action: str, **details) -> None:
    """Audit an OAuth step that does not change the stored credential (denied, bad state)."""
    _own(user, actor)
    _audit(
        user, actor, action, method=ConnectionMethod.OAUTH, target=configured_target(), **details
    )


def _own(user, actor: Actor):
    # Only the account holder manages the connection, never an agent or another account.
    if actor.type != ActorType.RESEARCHER or actor.id != str(user.pk):
        raise PermissionError("only the account holder manages a Zenodo connection")


@transaction.atomic
def connect(user, actor: Actor, token: str) -> ZenodoConnection:
    """Fallback: store (or replace) a pasted personal access token for the configured target."""
    _own(user, actor)
    token = (token or "").strip()
    if not token or len(token) > MAX_TOKEN_LENGTH or any(c.isspace() for c in token):
        raise InvalidToken("not a valid Zenodo token")
    target = configured_target()
    blob, key_id = encrypt(Secret(token), owner_id=user.pk, provider=PROVIDER)
    conn, _ = ZenodoConnection.objects.update_or_create(
        user=user,
        defaults={
            "target": target,
            "method": ConnectionMethod.TOKEN,
            "ciphertext": blob,
            "key_id": key_id,
            "refresh_ciphertext": None,
            "refresh_key_id": "",
            "expires_at": None,
            "scope": "",
            "refreshed_at": None,
            "valid": True,
        },
    )
    _audit(user, actor, "credential_connected", key_id=key_id, target=target, method="token")
    return conn


def _oauth_fields(tokens: zenodo_oauth.OAuthTokens, user, *, keep_scope: str = "") -> dict:
    """Encrypt a token response into model fields. The refresh token is optional."""
    blob, key_id = encrypt(Secret(tokens.access_token), owner_id=user.pk, provider=PROVIDER)
    fields = {
        "ciphertext": blob,
        "key_id": key_id,
        "expires_at": (
            timezone.now() + timedelta(seconds=tokens.expires_in) if tokens.expires_in else None
        ),
        "scope": " ".join(tokens.scope) or keep_scope,
        "refreshed_at": timezone.now(),
        "valid": True,
    }
    if tokens.refresh_token:
        rblob, rkey_id = encrypt(
            Secret(tokens.refresh_token), owner_id=user.pk, provider=REFRESH_PROVIDER
        )
        fields.update(refresh_ciphertext=rblob, refresh_key_id=rkey_id)
    return fields


@transaction.atomic
def connect_oauth(user, actor: Actor, tokens: zenodo_oauth.OAuthTokens) -> ZenodoConnection:
    """Store the tokens from a completed OAuth flow for the configured target, encrypted."""
    _own(user, actor)
    target = configured_target()
    defaults = {
        "target": target,
        "method": ConnectionMethod.OAUTH,
        "refresh_ciphertext": None,
        "refresh_key_id": "",
        **_oauth_fields(tokens, user),
    }
    conn, _ = ZenodoConnection.objects.update_or_create(user=user, defaults=defaults)
    _audit(
        user,
        actor,
        "credential_connected",
        key_id=conn.key_id,
        target=target,
        method="oauth",
        scope=conn.scope,
        refreshable=bool(conn.refresh_ciphertext),
    )
    return conn


@transaction.atomic
def disconnect(user, actor: Actor) -> bool:
    """Delete the stored ciphertext. Zenodo has no revocation endpoint (docs/auth.md), so the
    researcher removes the application, or revokes the personal token, on zenodo.org."""
    _own(user, actor)
    conn = ZenodoConnection.objects.filter(user=user).first()
    method = conn.method if conn else ""
    deleted, _ = ZenodoConnection.objects.filter(user=user).delete()
    if deleted:
        _audit(user, actor, "credential_deleted", method=method)
    return bool(deleted)


def status(user) -> dict:
    """What a settings page may show: never a token."""
    conn = ZenodoConnection.objects.filter(user=user).first()
    if conn is None:
        return {"connected": False}
    return {
        "connected": True,
        "target": conn.target,
        "valid": conn.valid,
        "method": conn.method,
        "oauth": conn.is_oauth,
        "expires_at": conn.expires_at,
        "scope": conn.scope,
    }


@transaction.atomic
def mark_invalid(user, actor: Actor) -> None:
    """Zenodo rejected the credential. It is not retried until the researcher connects again."""
    updated = ZenodoConnection.objects.filter(user=user, valid=True).update(valid=False)
    if updated:
        _audit(user, actor, "credential_invalid")


def _refresh_if_needed(user, actor: Actor) -> None:
    """Refresh an OAuth access token that has expired or is about to. One worker at a time.

    The row is locked (PostgreSQL) so two workers do not both spend a rotating refresh token.
    A refusal from Zenodo marks the connection invalid. An outage or misconfiguration leaves it
    alone, so a retry can succeed. Failures are raised after the transaction commits, so the
    `invalid` mark is kept.
    """
    failure: NotConnected | None = None
    with transaction.atomic():
        conn = ZenodoConnection.objects.select_for_update().get(user=user)
        if not conn.needs_refresh():
            return  # another worker refreshed it while this one waited for the lock
        if not conn.refresh_ciphertext:
            conn.valid = False
            conn.save(update_fields=["valid", "updated_at"])
            _audit(user, actor, "credential_invalid", reason="expired_without_refresh_token")
            failure = NotConnected("the Zenodo authorization expired; connect to Zenodo again")
        else:
            refresh = decrypt(
                conn.refresh_ciphertext,
                conn.refresh_key_id,
                owner_id=user.pk,
                provider=REFRESH_PROVIDER,
            )
            try:
                tokens = oauth_client().refresh(refresh.reveal())
            except zenodo_oauth.ZenodoOAuthError as exc:
                if exc.rejected:
                    conn.valid = False
                    conn.save(update_fields=["valid", "updated_at"])
                    _audit(user, actor, "credential_invalid", reason="refresh_rejected")
                    failure = NotConnected(
                        "Zenodo refused to renew the authorization; connect to Zenodo again"
                    )
                else:
                    failure = NotConnected("could not renew the Zenodo authorization; try again")
            else:
                for name, value in _oauth_fields(tokens, user, keep_scope=conn.scope).items():
                    setattr(conn, name, value)
                conn.save()
                _audit(
                    user,
                    actor,
                    "credential_refreshed",
                    key_id=conn.key_id,
                    target=conn.target,
                    rotated=bool(tokens.refresh_token and tokens.refresh_token != refresh.reveal()),
                )
    if failure:
        raise failure


def token_for_archival(user, actor: Actor) -> Secret:
    """Decrypt the owner's access token for the configured target. System actor only.

    An OAuth access token near its expiry is refreshed first.
    """
    if actor.type != ActorType.SYSTEM:
        raise PermissionError("only the system uses a stored Zenodo token")
    conn = ZenodoConnection.objects.filter(user=user).first()
    if conn is None:
        raise NotConnected("the submission owner has not connected Zenodo")
    if not conn.valid:
        raise NotConnected("the stored Zenodo authorization was rejected; connect to Zenodo again")
    if conn.target != configured_target():
        raise NotConnected(f"the stored token is for {conn.target}, not the configured target")
    if conn.needs_refresh():
        _refresh_if_needed(user, actor)
        conn = ZenodoConnection.objects.get(user=user)
    secret = decrypt(conn.ciphertext, conn.key_id, owner_id=user.pk, provider=PROVIDER)
    _audit(user, actor, "credential_used", key_id=conn.key_id, target=conn.target)
    return secret
