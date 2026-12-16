"""Zenodo OAuth 2.0 client: authorization code flow and token refresh (issue #23).

Zenodo runs InvenioRDM, whose OAuth2 server (Invenio-OAuth2Server) exposes, on both
https://zenodo.org and https://sandbox.zenodo.org:

* ``GET  /oauth/authorize``: sends a signed-out visitor to the login page, then asks the
  researcher to approve the requested scopes.
* ``POST /oauth/token``: form-encoded ``authorization_code`` and ``refresh_token`` grants with
  ``client_id`` and ``client_secret`` in the body. An unknown ``client_id`` answers 404.
* There is no revocation endpoint (``/oauth/revoke`` answers 404 and the server defines no such
  route), so a researcher removes an application's access on Zenodo itself.

The server does not enforce PKCE, so it is not used. The ``state`` parameter protects the flow.

This module never logs or prints a token, a code or the client secret. Error messages carry only
a fixed sentence and, at most, an OAuth error code from a short allow-list pattern. Tests replace
`get_client` with a fake or pass an ``opener`` that never reaches Zenodo.
"""

import json
import re
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field

from django.conf import settings

# The least access that guided archival needs: create and upload (`deposit:write`), then publish
# (`deposit:actions`). Zenodo has no narrower scope that allows publishing (docs/auth.md).
REQUIRED_SCOPES = ("deposit:write", "deposit:actions")
HOSTS = {"sandbox": "https://sandbox.zenodo.org", "production": "https://zenodo.org"}
AUTHORIZE_PATH = "/oauth/authorize"
TOKEN_PATH = "/oauth/token"  # noqa: S105 - a URL path, not a secret
TIMEOUT = 15
MAX_TOKEN_LENGTH = 500
_ERROR_CODE = re.compile(r"^[a-z_]{1,40}$")
# Zenodo answers these when the code or refresh token itself is bad. Anything else (network
# errors, 404 for an unknown client, 5xx) says nothing about the researcher's grant.
_REJECTED_STATUSES = (400, 401, 403)


class ZenodoOAuthError(Exception):
    """A failure talking to Zenodo's OAuth server. The message never contains secrets.

    ``rejected`` is true when Zenodo refused the code or refresh token, so the saved grant is
    dead and the researcher must connect again. It is false for outages and misconfiguration.
    """

    def __init__(self, message: str, *, code: str = "", rejected: bool = False):
        super().__init__(message)
        self.code = code
        self.rejected = rejected


@dataclass(frozen=True)
class OAuthTokens:
    access_token: str = field(repr=False)
    refresh_token: str | None = field(repr=False)
    expires_in: int | None
    scope: tuple[str, ...]


def _opener_default(req, timeout=TIMEOUT):
    return urllib.request.urlopen(req, timeout=timeout)  # noqa: S310 - https hosts from HOSTS


def _clean_token(value, what: str) -> str:
    if not isinstance(value, str) or not value or len(value) > MAX_TOKEN_LENGTH:
        raise ZenodoOAuthError(f"Zenodo returned an invalid {what}")
    if any(c.isspace() for c in value):
        raise ZenodoOAuthError(f"Zenodo returned an invalid {what}")
    return value


def parse_token_response(body, *, enforce_scope: bool) -> OAuthTokens:
    """Validate a /oauth/token JSON response. Raises ZenodoOAuthError, never echoing it."""
    if not isinstance(body, dict):
        raise ZenodoOAuthError("Zenodo returned an unreadable token response")
    access = _clean_token(body.get("access_token"), "access token")
    token_type = body.get("token_type")
    if not isinstance(token_type, str) or token_type.lower() != "bearer":
        raise ZenodoOAuthError("Zenodo returned an unexpected token type")
    refresh = body.get("refresh_token")
    refresh = _clean_token(refresh, "refresh token") if refresh else None
    expires_in = body.get("expires_in")
    if expires_in is not None:
        if isinstance(expires_in, bool) or not isinstance(expires_in, int) or expires_in <= 0:
            raise ZenodoOAuthError("Zenodo returned an invalid token lifetime")
    raw_scope = body.get("scope")
    if isinstance(raw_scope, str):
        scope = tuple(raw_scope.split())
    elif isinstance(raw_scope, list) and all(isinstance(s, str) for s in raw_scope):
        scope = tuple(raw_scope)
    else:
        scope = ()
    if enforce_scope and scope and not set(REQUIRED_SCOPES) <= set(scope):
        raise ZenodoOAuthError(
            "Zenodo did not grant the permissions needed to archive", rejected=True
        )
    return OAuthTokens(access, refresh, expires_in, scope)


class ZenodoOAuthClient:
    def __init__(self, target: str, *, opener=None):
        if target not in HOSTS:
            raise ZenodoOAuthError("unknown Zenodo target")
        self.target = target
        self.base = HOSTS[target]
        self._opener = opener or _opener_default

    @property
    def _app(self) -> dict:
        return settings.ZENODO_OAUTH.get(self.target, {})

    @property
    def configured(self) -> bool:
        """True when this target's OAuth application id and secret are both set."""
        return bool(self._app.get("client_id") and self._app.get("client_secret"))

    def authorize_url(self, state: str) -> str:
        if not self.configured:
            raise ZenodoOAuthError("Zenodo OAuth is not configured for this server")
        query = urllib.parse.urlencode(
            {
                "client_id": self._app["client_id"],
                "response_type": "code",
                "scope": " ".join(REQUIRED_SCOPES),
                "redirect_uri": settings.ZENODO_OAUTH_REDIRECT_URI,
                "state": state,
            }
        )
        return f"{self.base}{AUTHORIZE_PATH}?{query}"

    def exchange_code(self, code: str) -> OAuthTokens:
        form = {
            "grant_type": "authorization_code",
            "code": code,
            "redirect_uri": settings.ZENODO_OAUTH_REDIRECT_URI,
        }
        return self._token(form, enforce_scope=True)

    def refresh(self, refresh_token: str) -> OAuthTokens:
        tokens = self._token(
            {"grant_type": "refresh_token", "refresh_token": refresh_token}, enforce_scope=False
        )
        # Zenodo may rotate the refresh token. If it does not, the old one stays valid.
        return (
            tokens
            if tokens.refresh_token
            else OAuthTokens(tokens.access_token, refresh_token, tokens.expires_in, tokens.scope)
        )

    def _token(self, form: dict, *, enforce_scope: bool) -> OAuthTokens:
        if not self.configured:
            raise ZenodoOAuthError("Zenodo OAuth is not configured for this server")
        data = urllib.parse.urlencode(
            {
                **form,
                "client_id": self._app["client_id"],
                "client_secret": self._app["client_secret"],
            }
        ).encode()
        req = urllib.request.Request(  # noqa: S310 - https host from HOSTS
            f"{self.base}{TOKEN_PATH}",
            data=data,
            headers={"Accept": "application/json"},
            method="POST",
        )
        try:
            with self._opener(req, timeout=TIMEOUT) as resp:
                body = json.load(resp)
        except urllib.error.HTTPError as exc:
            raise self._http_error(exc) from None
        except (OSError, ValueError):
            raise ZenodoOAuthError("could not reach Zenodo's OAuth server") from None
        return parse_token_response(body, enforce_scope=enforce_scope)

    @staticmethod
    def _http_error(exc: urllib.error.HTTPError) -> ZenodoOAuthError:
        code = ""
        try:
            payload = json.load(exc)
            candidate = payload.get("error") if isinstance(payload, dict) else None
            if isinstance(candidate, str) and _ERROR_CODE.match(candidate):
                code = candidate
        except (OSError, ValueError):
            pass
        rejected = exc.code in _REJECTED_STATUSES
        if exc.code == 404:
            message = "Zenodo does not recognise this application's client id"
        elif rejected:
            message = "Zenodo refused the authorization"
        else:
            message = "Zenodo's OAuth server returned an error"
        return ZenodoOAuthError(message, code=code, rejected=rejected)


def get_client(target: str) -> ZenodoOAuthClient:
    return ZenodoOAuthClient(target)
