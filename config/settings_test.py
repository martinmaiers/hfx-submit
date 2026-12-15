"""Settings for the test suite. Uses a fixed, non-secret key."""

import os

os.environ.setdefault("DJANGO_SECRET_KEY", "test-only-not-a-secret")

from .settings import *  # noqa: E402, F403

SECURE_SSL_REDIRECT = False
