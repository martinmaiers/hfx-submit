import pytest
from django.contrib.auth import get_user_model
from django.test import RequestFactory
from django.urls import reverse
from rest_framework.authentication import SessionAuthentication, TokenAuthentication
from rest_framework.test import APIClient

from api.permissions import IsHumanSession


@pytest.fixture
def user(db):
    return get_user_model().objects.create_user("ada", password="x")  # noqa: S106


def test_me_requires_authentication_with_error_envelope(db):
    response = APIClient().get(reverse("v1:me"))
    assert response.status_code == 403
    assert response.json() == {
        "error": {
            "code": "not_authenticated",
            "message": "Authentication credentials were not provided.",
            "details": None,
        }
    }


def test_me_returns_current_user(user):
    client = APIClient()
    client.force_login(user)
    response = client.get("/api/v1/me")
    assert response.status_code == 200
    assert response.json() == {"id": user.id, "username": "ada"}


def test_unknown_api_path_is_404(user):
    client = APIClient()
    client.force_login(user)
    assert client.get("/api/v1/nope").status_code == 404


def test_method_not_allowed_uses_envelope(user):
    client = APIClient()
    client.force_login(user)
    response = client.post("/api/v1/me", {}, format="json")
    assert response.status_code == 405
    assert response.json()["error"]["code"] == "method_not_allowed"


def _request(user, authenticator):
    request = RequestFactory().get("/")
    request.user = user
    request.successful_authenticator = authenticator
    return request


def test_is_human_session_accepts_session_only(user):
    perm = IsHumanSession()
    assert perm.has_permission(_request(user, SessionAuthentication()), None)
    assert not perm.has_permission(_request(user, TokenAuthentication()), None)
    assert not perm.has_permission(_request(user, None), None)


def test_validation_error_envelope_has_details():
    from rest_framework.exceptions import ValidationError

    from api.errors import exception_handler

    response = exception_handler(ValidationError({"title": ["Required."]}), {})
    assert response.data == {
        "error": {
            "code": "validation_error",
            "message": "Invalid input.",
            "details": {"title": ["Required."]},
        }
    }
