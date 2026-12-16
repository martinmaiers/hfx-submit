"""Django settings. All deployment-specific values come from the environment."""

import os
from pathlib import Path

import dj_database_url

BASE_DIR = Path(__file__).resolve().parent.parent

DEBUG = os.environ.get("DJANGO_DEBUG", "") == "1"

# Never ship a default secret. Development and CI must set DJANGO_SECRET_KEY.
SECRET_KEY = os.environ.get("DJANGO_SECRET_KEY", "")
if not SECRET_KEY:
    if DEBUG:
        SECRET_KEY = "insecure-development-only-key"  # noqa: S105
    else:
        raise RuntimeError("DJANGO_SECRET_KEY must be set")

ALLOWED_HOSTS = [h for h in os.environ.get("DJANGO_ALLOWED_HOSTS", "").split(",") if h]
if DEBUG and not ALLOWED_HOSTS:
    ALLOWED_HOSTS = ["localhost", "127.0.0.1"]

INSTALLED_APPS = [
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "rest_framework",
    "django_htmx",
    "core",
    "accounts",
    "submissions",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    "django_htmx.middleware.HtmxMiddleware",
]

ROOT_URLCONF = "config.urls"
WSGI_APPLICATION = "config.wsgi.application"
ASGI_APPLICATION = "config.asgi.application"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
                "web.context.layout",
            ]
        },
    }
]

# PostgreSQL is the target database. SQLite is allowed only for quick local runs.
DATABASES = {
    "default": dj_database_url.config(
        env="DATABASE_URL", default=f"sqlite:///{BASE_DIR / 'db.sqlite3'}"
    )
}

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
USE_TZ = True
TIME_ZONE = "UTC"
LANGUAGE_CODE = "en-us"
STATIC_URL = "static/"
# collectstatic target. WhiteNoise serves it from the web container (docs/deployment.md).
STATIC_ROOT = BASE_DIR / "staticfiles"
STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {"BACKEND": "whitenoise.storage.CompressedStaticFilesStorage"},
}

REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": ["rest_framework.authentication.SessionAuthentication"],
    "DEFAULT_PERMISSION_CLASSES": ["rest_framework.permissions.IsAuthenticated"],
}

if not DEBUG:
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True
    # TLS ends at Caddy, which sets X-Forwarded-Proto. Gunicorn must only be reachable from it.
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
    SECURE_SSL_REDIRECT = os.environ.get("DJANGO_SECURE_SSL_REDIRECT", "1") == "1"
    SECURE_REDIRECT_EXEMPT = [r"^healthz$"]  # container health check calls it over plain HTTP
    # Short first, raise once HTTPS is confirmed (docs/runbook.md). 0 disables.
    SECURE_HSTS_SECONDS = int(os.environ.get("DJANGO_HSTS_SECONDS", "3600"))
    SECURE_HSTS_INCLUDE_SUBDOMAINS = SECURE_HSTS_SECONDS > 3600
    SECURE_CONTENT_TYPE_NOSNIFF = True

CSRF_TRUSTED_ORIGINS = [
    o for o in os.environ.get("DJANGO_CSRF_TRUSTED_ORIGINS", "").split(",") if o
]
# Cap request bodies held in memory. Large uploads stream through the worker (ADR 0010).
DATA_UPLOAD_MAX_MEMORY_SIZE = int(os.environ.get("DJANGO_MAX_BODY_BYTES", str(2 * 1024 * 1024)))

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "handlers": {"console": {"class": "logging.StreamHandler"}},
    "root": {"handlers": ["console"], "level": os.environ.get("DJANGO_LOG_LEVEL", "INFO")},
}

# ORCID sign-in. Secrets come from the environment only. Defaults point at the sandbox.
ORCID_BASE_URL = os.environ.get("ORCID_BASE_URL", "https://sandbox.orcid.org")
ORCID_CLIENT_ID = os.environ.get("ORCID_CLIENT_ID", "")
ORCID_CLIENT_SECRET = os.environ.get("ORCID_CLIENT_SECRET", "")
ORCID_REDIRECT_URI = os.environ.get(
    "ORCID_REDIRECT_URI", "http://localhost:8000/auth/orcid/callback/"
)
LOGIN_URL = "login"

# --- API (issue #39). Kept in one block so it merges cleanly with other settings edits. ---
INSTALLED_APPS += ["api", "drf_spectacular", "drf_spectacular_sidecar"]
REST_FRAMEWORK.update(
    {
        "DEFAULT_AUTHENTICATION_CLASSES": [
            "rest_framework.authentication.SessionAuthentication",
            "api.authentication.ApiTokenAuthentication",
        ],
        "EXCEPTION_HANDLER": "api.errors.exception_handler",
        "DEFAULT_PAGINATION_CLASS": "api.pagination.DefaultCursorPagination",
        "DEFAULT_RENDERER_CLASSES": ["rest_framework.renderers.JSONRenderer"],
        "DEFAULT_PARSER_CLASSES": ["rest_framework.parsers.JSONParser"],
        "DEFAULT_SCHEMA_CLASS": "drf_spectacular.openapi.AutoSchema",
        "DEFAULT_THROTTLE_CLASSES": [
            "rest_framework.throttling.AnonRateThrottle",
            "rest_framework.throttling.UserRateThrottle",
        ],
        "DEFAULT_THROTTLE_RATES": {"anon": "30/min", "user": "300/min"},
    }
)

SPECTACULAR_SETTINGS = {
    "TITLE": "HFX Submit API",
    "DESCRIPTION": "Submission API for HFX frequency datasets. See docs/api-design.md.",
    "VERSION": "1.0.0",
    "SERVE_INCLUDE_SCHEMA": False,
    "SCHEMA_PATH_PREFIX": r"/api/v[0-9]+",
    "SERVE_PERMISSIONS": ["rest_framework.permissions.AllowAny"],
    # Self-host Swagger UI assets (no third-party CDN at runtime).
    "SWAGGER_UI_DIST": "SIDECAR",
    "SWAGGER_UI_FAVICON_HREF": "SIDECAR",
    "REDOC_DIST": "SIDECAR",
}

# Public base URL, e.g. https://submit.immunepolymorphismsociety.org.
# Used for the OpenAPI "servers" entry. Unset in dev and tests.
PUBLIC_BASE_URL = os.environ.get("HFX_PUBLIC_BASE_URL", "").rstrip("/")
if PUBLIC_BASE_URL:
    SPECTACULAR_SETTINGS["SERVERS"] = [{"url": PUBLIC_BASE_URL, "description": "HFX Submit"}]

# --- Wizard (issue #27). Own block so it merges cleanly with other settings edits. ---
INSTALLED_APPS += ["django.contrib.staticfiles", "web"]
# SPDX ids offered in the wizard: the SIP licensing policy section 5.1 list (Board approval
# pending), minus custom licenses, which need curator review. Names and URLs are in
# submissions/hfx_metadata.py.
WIZARD_LICENSES = [
    "CC0-1.0",
    "CC-BY-4.0",
    "CC-BY-SA-4.0",
    "CC-BY-NC-4.0",
    "CC-BY-ND-4.0",
    "CC-BY-NC-ND-4.0",
]

# --- Deployment (issues #47, #48). Task queue per ADR 0013; the worker is its own service. ---
# procrastinate's migrations need PostgreSQL, so on the SQLite fallback the queue is not installed
# and `submissions.jobs.enqueue` runs each step inline. CI and production use PostgreSQL.
if "postgresql" in DATABASES["default"]["ENGINE"]:
    INSTALLED_APPS += ["procrastinate.contrib.django"]

# --- Curator dashboard (issue #32). ---
INSTALLED_APPS += ["curation"]

# --- Zenodo archival (issues #22, #34). Own block so it merges cleanly. ---
# "sandbox" is the default. A deployment must opt in to "production" explicitly.
ZENODO_TARGET = os.environ.get("HFX_ZENODO_TARGET", "sandbox")
# Credential encryption keys (ADR 0008): "key_id:base64-of-32-bytes" pairs, comma separated. The
# first key encrypts, all keys decrypt. Environment only, apart from the database and backups.
CREDENTIAL_KEYS = os.environ.get("HFX_CREDENTIAL_KEYS", "")

# --- Zenodo OAuth (issue #23). One OAuth application per Zenodo server, registered by the ---
# --- operator. A deployment uses the application for its HFX_ZENODO_TARGET. Environment only. ---
ZENODO_OAUTH = {
    "sandbox": {
        "client_id": os.environ.get("HFX_ZENODO_SANDBOX_CLIENT_ID", ""),
        "client_secret": os.environ.get("HFX_ZENODO_SANDBOX_CLIENT_SECRET", ""),
    },
    "production": {
        "client_id": os.environ.get("HFX_ZENODO_PRODUCTION_CLIENT_ID", ""),
        "client_secret": os.environ.get("HFX_ZENODO_PRODUCTION_CLIENT_SECRET", ""),
    },
}
# Registered with Zenodo as the application's redirect URI, identical for both applications:
# https://submit.immunepolymorphismsociety.org/auth/zenodo/callback/
ZENODO_OAUTH_REDIRECT_URI = os.environ.get("HFX_ZENODO_REDIRECT_URI") or (
    f"{PUBLIC_BASE_URL or 'http://localhost:8000'}/auth/zenodo/callback/"
)

# Run background steps inline instead of through the queue. Always on without procrastinate.
HFX_TASKS_EAGER = os.environ.get("HFX_TASKS_EAGER", "") == "1"
