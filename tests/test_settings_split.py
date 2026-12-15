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
