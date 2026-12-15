"""The one place that encrypts and decrypts stored credentials (ADR 0008, docs/secrets-policy.md).

AES-256-GCM from `cryptography`. Keys come from `settings.CREDENTIAL_KEYS`
("key_id:base64key" pairs). The first key encrypts, every listed key decrypts, which allows
rotation. The owner and provider are bound to the ciphertext as associated data, so a value
copied to another row does not decrypt.
"""

import base64
import binascii
import os

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from django.conf import settings
from django.core.exceptions import ImproperlyConfigured

NONCE_BYTES = 12


class CredentialError(Exception):
    """A credential could not be decrypted. The message never contains secret material."""


class Secret:
    """Holds a secret string. `str` and `repr` print `***` so it cannot leak into logs."""

    __slots__ = ("_value",)

    def __init__(self, value: str):
        self._value = value

    def reveal(self) -> str:
        return self._value

    def __repr__(self) -> str:
        return "Secret(***)"

    __str__ = __repr__

    def __reduce__(self):
        raise TypeError("a Secret cannot be pickled")


def _keys() -> dict[str, bytes]:
    """Parsed keys in configured order. Raises ImproperlyConfigured without echoing key text."""
    keys: dict[str, bytes] = {}
    for item in filter(None, (p.strip() for p in settings.CREDENTIAL_KEYS.split(","))):
        key_id, _, raw = item.partition(":")
        try:
            key = base64.b64decode(raw, validate=True)
        except (binascii.Error, ValueError):
            key = b""
        if not key_id or len(key) != 32:
            raise ImproperlyConfigured(
                "HFX_CREDENTIAL_KEYS must be 'key_id:base64' pairs of 32-byte keys"
            )
        keys[key_id] = key
    if not keys:
        raise ImproperlyConfigured("HFX_CREDENTIAL_KEYS is not set")
    return keys


def _aad(owner_id: int, provider: str) -> bytes:
    return f"{provider}:{owner_id}".encode()


def encrypt(secret: Secret, *, owner_id: int, provider: str) -> tuple[bytes, str]:
    """Return (nonce + ciphertext, key_id) using the first configured key."""
    key_id, key = next(iter(_keys().items()))
    nonce = os.urandom(NONCE_BYTES)
    data = AESGCM(key).encrypt(nonce, secret.reveal().encode(), _aad(owner_id, provider))
    return nonce + data, key_id


def decrypt(blob: bytes, key_id: str, *, owner_id: int, provider: str) -> Secret:
    key = _keys().get(key_id)
    if key is None:
        raise CredentialError(f"encryption key {key_id!r} is not configured")
    blob = bytes(blob)
    try:
        plain = AESGCM(key).decrypt(
            blob[:NONCE_BYTES], blob[NONCE_BYTES:], _aad(owner_id, provider)
        )
    except InvalidTag:
        raise CredentialError("stored credential does not decrypt") from None
    return Secret(plain.decode())
