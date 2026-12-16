"""Production settings for the Lightsail server (compose.yaml sets DJANGO_SETTINGS_MODULE).

Fails fast at start-up instead of running with an unsafe value.
"""

import os

if os.environ.get("DJANGO_DEBUG", "") == "1":
    raise RuntimeError("DJANGO_DEBUG must not be set in production")

from .settings import *  # noqa: E402, F403
from .settings import (  # noqa: E402
    ALLOWED_HOSTS,
    DATABASES,
    ZENODO_OAUTH,
    ZENODO_OAUTH_REDIRECT_URI,
)

DEBUG = False

if not ALLOWED_HOSTS:
    raise RuntimeError("DJANGO_ALLOWED_HOSTS must be set in production")
if "postgresql" not in DATABASES["default"]["ENGINE"]:
    raise RuntimeError("DATABASE_URL must point at PostgreSQL in production")

# Zenodo OAuth (issue #23): an id without its secret, or a plain-http callback, is a setup error.
for _target, _app in ZENODO_OAUTH.items():
    if bool(_app["client_id"]) != bool(_app["client_secret"]):
        raise RuntimeError(f"Zenodo {_target} OAuth needs both a client id and a client secret")
if any(_app["client_id"] for _app in ZENODO_OAUTH.values()) and not (
    ZENODO_OAUTH_REDIRECT_URI.startswith("https://")
):
    raise RuntimeError("HFX_ZENODO_REDIRECT_URI must be an https:// URL in production")

SECURE_REFERRER_POLICY = "same-origin"
SECURE_CROSS_ORIGIN_OPENER_POLICY = "same-origin"
X_FRAME_OPTIONS = "DENY"
SESSION_COOKIE_HTTPONLY = True
CONN_MAX_AGE = int(os.environ.get("DJANGO_CONN_MAX_AGE", "60"))
CONN_HEALTH_CHECKS = True
