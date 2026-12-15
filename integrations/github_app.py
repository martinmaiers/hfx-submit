"""GitHub App authentication and a minimal REST client (issue #24, ADR 0015, secrets-policy).

The app signs a short-lived RS256 JWT with its private key, exchanges it for an installation
token and uses that token for the REST calls. The key is read from the file named by
`HFX_GITHUB_APP_KEY_FILE` on every use and never stored. The installation token lives in memory
only (`Token`), prints as `***` and is scrubbed from every error message. Only the standard
library and `cryptography` (already a dependency) are used. Tests inject `opener`, so they never
reach GitHub.

Settings are read from Django settings first (`GITHUB_APP_ID` and so on), then from the
environment variables `HFX_GITHUB_APP_ID`, `HFX_GITHUB_APP_KEY_FILE`,
`HFX_GITHUB_INSTALLATION_ID` and `HFX_PHYCUS_REPO`.
"""

import base64
import json
import os
import re
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding

API = "https://api.github.com"
DEFAULT_PHYCUS_REPO = "societyforimmunepolymorphism/phycus"
TIMEOUT = 30
MAX_ERROR = 300
# Token shapes GitHub may echo in an error body (installation, user, app tokens, JWTs).
TOKEN_PATTERN = re.compile(r"gh[pousr]_[A-Za-z0-9_]+|eyJ[A-Za-z0-9_-]+\.[A-Za-z0-9_.-]+")
# Least privilege (ADR 0015): the installation token is narrowed to these, whatever the app has.
TOKEN_PERMISSIONS = {"contents": "write", "pull_requests": "write"}


class GitHubError(Exception):
    """A GitHub call failed. `status` is the HTTP status, or None for a network error."""

    def __init__(self, message: str, status: int | None = None):
        super().__init__(message)
        self.status = status


class AppConfigError(GitHubError):
    """The GitHub App is not configured, or its key cannot be used."""


@dataclass(frozen=True)
class AppConfig:
    app_id: str
    key_file: str
    installation_id: str
    repo: str


def _setting(name: str, default: str = "") -> str:
    from django.conf import settings

    value = getattr(settings, f"GITHUB_{name}", None) or os.environ.get(f"HFX_GITHUB_{name}")
    return str(value).strip() if value else default


def phycus_repo() -> str:
    from django.conf import settings

    value = getattr(settings, "PHYCUS_REPO", None) or os.environ.get("HFX_PHYCUS_REPO")
    return str(value).strip() if value else DEFAULT_PHYCUS_REPO


def load_config() -> AppConfig:
    cfg = AppConfig(
        app_id=_setting("APP_ID"),
        key_file=_setting("APP_KEY_FILE"),
        installation_id=_setting("INSTALLATION_ID"),
        repo=phycus_repo(),
    )
    missing = [
        n
        for n, v in (
            ("HFX_GITHUB_APP_ID", cfg.app_id),
            ("HFX_GITHUB_APP_KEY_FILE", cfg.key_file),
            ("HFX_GITHUB_INSTALLATION_ID", cfg.installation_id),
        )
        if not v
    ]
    if missing:
        raise AppConfigError("GitHub App is not configured: " + ", ".join(missing))
    if cfg.repo.count("/") != 1:
        raise AppConfigError("HFX_PHYCUS_REPO must look like owner/name")
    return cfg


def _b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def make_jwt(app_id: str, key_pem: bytes, *, now: float | None = None) -> str:
    """RS256 app JWT. GitHub allows at most 10 minutes, and asks for `iat` 60 s in the past."""
    now = int(now if now is not None else time.time())
    header = {"alg": "RS256", "typ": "JWT"}
    claims = {"iat": now - 60, "exp": now + 540, "iss": str(app_id)}
    signing_input = ".".join(
        _b64url(json.dumps(part, separators=(",", ":")).encode()) for part in (header, claims)
    )
    try:
        key = serialization.load_pem_private_key(key_pem, password=None)
        signature = key.sign(signing_input.encode(), padding.PKCS1v15(), hashes.SHA256())
    except (ValueError, TypeError, AttributeError) as exc:
        raise AppConfigError(
            f"the GitHub App private key is unusable: {type(exc).__name__}"
        ) from None
    return f"{signing_input}.{_b64url(signature)}"


class Token:
    """A bearer token that never prints. `reveal()` is the only way to read it."""

    __slots__ = ("_value",)

    def __init__(self, value: str):
        self._value = value

    def reveal(self) -> str:
        return self._value

    def __repr__(self) -> str:
        return "Token(***)"

    __str__ = __repr__


class _NoRedirects(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


class GitHubClient:
    """JSON over HTTPS to api.github.com. Redirects are refused so the token cannot leak."""

    def __init__(self, token: Token, *, opener=None):
        self._token = token
        self._open = opener or urllib.request.build_opener(_NoRedirects).open

    def request(self, method: str, path: str, body: dict | None = None, *, bearer=None):
        """Return `(status, parsed JSON or None)`. Raise GitHubError on any status >= 400."""
        return _call(self._open, method, path, body, bearer or self._token)

    def get_or_none(self, path: str):
        """GET, with a 404 answered as None."""
        try:
            return self.request("GET", path)[1]
        except GitHubError as exc:
            if exc.status == 404:
                return None
            raise


def _call(open_url, method: str, path: str, body, bearer):
    secret = bearer.reveal()
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(API + path, data=data, method=method)  # noqa: S310 fixed https base
    req.add_header("Authorization", f"Bearer {secret}")
    req.add_header("Accept", "application/vnd.github+json")
    req.add_header("X-GitHub-Api-Version", "2022-11-28")
    req.add_header("User-Agent", "hfx-submit")
    if data is not None:
        req.add_header("Content-Type", "application/json")
    try:
        with open_url(req, timeout=TIMEOUT) as resp:
            raw = resp.read()
            status = getattr(resp, "status", 200)
    except urllib.error.HTTPError as exc:
        detail = ""
        try:
            detail = str(json.loads(exc.read() or b"{}").get("message", ""))
        except (ValueError, AttributeError, OSError):
            pass
        message = f"GitHub {method} {path} answered {exc.code}: {detail}"
        raise GitHubError(
            TOKEN_PATTERN.sub("***", message.replace(secret, "***"))[:MAX_ERROR], exc.code
        ) from None
    except OSError as exc:
        raise GitHubError(f"GitHub {method} {path} failed: {type(exc).__name__}") from None
    try:
        return status, (json.loads(raw) if raw else None)
    except ValueError:
        raise GitHubError(f"GitHub {method} {path} returned invalid JSON", status) from None


def installation_client(config: AppConfig | None = None, *, opener=None, now=None) -> GitHubClient:
    """Exchange the app JWT for an installation token (about one hour, memory only)."""
    config = config or load_config()
    try:
        key_pem = Path(config.key_file).read_bytes()
    except OSError as exc:
        raise AppConfigError(f"cannot read the GitHub App key file: {type(exc).__name__}") from None
    jwt = Token(make_jwt(config.app_id, key_pem, now=now))
    open_url = opener or urllib.request.build_opener(_NoRedirects).open
    repo_name = config.repo.split("/", 1)[1]
    _, data = _call(
        open_url,
        "POST",
        f"/app/installations/{config.installation_id}/access_tokens",
        {"repositories": [repo_name], "permissions": TOKEN_PERMISSIONS},
        jwt,
    )
    value = (data or {}).get("token")
    if not value:
        raise GitHubError("GitHub did not return an installation token")
    return GitHubClient(Token(value), opener=open_url)
