"""ORCID OpenID Connect adapter (authorization code flow).

The token response is received directly from the ORCID token endpoint over TLS, so the
returned ``orcid`` and ``name`` are trusted without verifying an ID token signature
(OIDC Core 3.1.3.7). Tests replace this client with a fake.
"""

import json
import re
import urllib.parse
import urllib.request
from dataclasses import dataclass

from django.conf import settings

ORCID_RE = re.compile(r"^\d{4}-\d{4}-\d{4}-\d{3}[\dX]$")


class OrcidError(Exception):
    """Raised for any failure talking to ORCID. Messages never contain secrets."""


@dataclass(frozen=True)
class OrcidIdentity:
    orcid: str
    name: str


def is_valid_orcid(value: str) -> bool:
    """Format and ISO 7064 mod 11-2 checksum."""
    if not ORCID_RE.match(value):
        return False
    digits = value.replace("-", "")
    total = 0
    for ch in digits[:-1]:
        total = (total + int(ch)) * 2
    check = (12 - total % 11) % 11
    return digits[-1] == ("X" if check == 10 else str(check))


class OrcidClient:
    def authorize_url(self, state: str) -> str:
        query = urllib.parse.urlencode(
            {
                "client_id": settings.ORCID_CLIENT_ID,
                "response_type": "code",
                "scope": "openid",
                "redirect_uri": settings.ORCID_REDIRECT_URI,
                "state": state,
            }
        )
        return f"{settings.ORCID_BASE_URL}/oauth/authorize?{query}"

    def exchange_code(self, code: str) -> OrcidIdentity:
        data = urllib.parse.urlencode(
            {
                "client_id": settings.ORCID_CLIENT_ID,
                "client_secret": settings.ORCID_CLIENT_SECRET,
                "grant_type": "authorization_code",
                "code": code,
                "redirect_uri": settings.ORCID_REDIRECT_URI,
            }
        ).encode()
        req = urllib.request.Request(  # noqa: S310 - fixed https base URL from settings
            f"{settings.ORCID_BASE_URL}/oauth/token",
            data=data,
            headers={"Accept": "application/json"},
        )
        try:
            with urllib.request.urlopen(req, timeout=10) as resp:  # noqa: S310
                body = json.load(resp)
        except (OSError, ValueError) as exc:
            raise OrcidError("ORCID token exchange failed") from exc
        orcid = body.get("orcid", "")
        if not isinstance(orcid, str) or not is_valid_orcid(orcid):
            raise OrcidError("ORCID response had no valid iD")
        name = body.get("name") or ""
        return OrcidIdentity(orcid=orcid, name=name if isinstance(name, str) else "")


def get_client() -> OrcidClient:
    return OrcidClient()
