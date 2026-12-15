"""Settings for the test suite. Uses a fixed, non-secret key."""

import os

os.environ.setdefault("DJANGO_SECRET_KEY", "test-only-not-a-secret")

from .settings import *  # noqa: E402, F403

SECURE_SSL_REDIRECT = False
# Most tests exercise the steps inline. tests/test_jobs.py turns the queue on per test.
HFX_TASKS_EAGER = True
