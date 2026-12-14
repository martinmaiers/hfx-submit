import importlib

import pytest
from django.conf import settings


def test_api_requires_authentication_by_default():
    perms = settings.REST_FRAMEWORK["DEFAULT_PERMISSION_CLASSES"]
    assert perms == ["rest_framework.permissions.IsAuthenticated"]


def test_missing_secret_key_outside_debug_is_rejected(monkeypatch):
    import config.settings as s

    monkeypatch.delenv("DJANGO_SECRET_KEY", raising=False)
    monkeypatch.delenv("DJANGO_DEBUG", raising=False)
    with pytest.raises(RuntimeError):
        importlib.reload(s)
    monkeypatch.setenv("DJANGO_SECRET_KEY", "x")
    importlib.reload(s)
