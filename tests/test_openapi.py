"""Contract tests: the checked-in schema matches the code, and the docs endpoints work."""

import io
from pathlib import Path

import yaml
from django.core.management import call_command
from django.urls import reverse

SCHEMA_FILE = Path(__file__).resolve().parent.parent / "docs" / "openapi.yaml"


def generate():
    out = io.StringIO()
    call_command("spectacular", "--validate", "--fail-on-warn", stdout=out)
    return out.getvalue()


def test_checked_in_schema_is_current():
    # Regenerate with: make schema
    assert SCHEMA_FILE.read_text() == generate()


def test_schema_describes_v1_contract():
    schema = yaml.safe_load(generate())
    assert "/api/v1/me" in schema["paths"]
    assert all(p.startswith("/api/v1/") for p in schema["paths"])
    assert "get" in schema["paths"]["/api/v1/me"]


def test_schema_and_docs_are_served_without_login(client):
    assert client.get(reverse("v1:schema")).status_code == 200
    assert client.get(reverse("v1:docs")).status_code == 200
