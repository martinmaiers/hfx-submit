"""The production settings refuse unsafe configuration; the dev settings never run secure-only."""

import os
import subprocess
import sys

import pytest


def _import(module, **env):
    clean = {k: v for k, v in os.environ.items() if not k.startswith("DJANGO_")}
    clean.pop("DATABASE_URL", None)
    clean.update(env)
    return subprocess.run(  # noqa: S603 - fixed interpreter and module names
        [sys.executable, "-c", f"import {module} as s; print(s.DEBUG)"],
        env=clean,
        capture_output=True,
        text=True,
    )


PROD_OK = {
    "DJANGO_SECRET_KEY": "x" * 50,
    "DJANGO_ALLOWED_HOSTS": "submit.example.org",
    "DATABASE_URL": "postgres://u:p@db:5432/d",
}


def test_prod_settings_load_with_full_config():
    r = _import("config.settings_prod", **PROD_OK)
    assert r.returncode == 0, r.stderr
    assert r.stdout.strip() == "False"


@pytest.mark.parametrize(
    "override, message",
    [
        ({"DJANGO_DEBUG": "1"}, "DJANGO_DEBUG"),
        ({"DJANGO_ALLOWED_HOSTS": ""}, "DJANGO_ALLOWED_HOSTS"),
        ({"DATABASE_URL": "sqlite:///x.db"}, "PostgreSQL"),
        ({"DJANGO_SECRET_KEY": ""}, "DJANGO_SECRET_KEY"),
    ],
)
def test_prod_settings_refuse_unsafe_config(override, message):
    r = _import("config.settings_prod", **{**PROD_OK, **override})
    assert r.returncode != 0
    assert message in r.stderr


def test_dev_settings_run_without_secrets():
    r = _import("config.settings_dev")
    assert r.returncode == 0, r.stderr
    assert r.stdout.strip() == "True"


@pytest.mark.parametrize(
    "override",
    [
        {"HFX_ZENODO_SANDBOX_CLIENT_ID": "id-only"},
        {"HFX_ZENODO_PRODUCTION_CLIENT_SECRET": "secret-only"},
    ],
)
def test_prod_settings_refuse_half_configured_zenodo_oauth(override):
    r = _import("config.settings_prod", **{**PROD_OK, **override})
    assert r.returncode != 0
    assert "client id and a client secret" in r.stderr


def test_prod_settings_refuse_a_plain_http_zenodo_callback():
    env = {
        **PROD_OK,
        "HFX_ZENODO_SANDBOX_CLIENT_ID": "id",
        "HFX_ZENODO_SANDBOX_CLIENT_SECRET": "secret",
        "HFX_ZENODO_REDIRECT_URI": "http://submit.example.org/auth/zenodo/callback/",
    }
    r = _import("config.settings_prod", **env)
    assert r.returncode != 0 and "https://" in r.stderr
    assert "secret" not in r.stderr.replace("client secret", "")  # the value is never echoed


def test_prod_settings_accept_a_configured_zenodo_application():
    env = {
        **PROD_OK,
        "HFX_PUBLIC_BASE_URL": "https://submit.example.org",
        "HFX_ZENODO_SANDBOX_CLIENT_ID": "id",
        "HFX_ZENODO_SANDBOX_CLIENT_SECRET": "secret",
    }
    assert _import("config.settings_prod", **env).returncode == 0
