import pytest
from django.urls import reverse

from accounts.models import Profile
from integrations import orcid
from integrations.orcid import OrcidError, OrcidIdentity

GOOD = "0000-0002-1825-0097"


class FakeClient:
    def __init__(self, identity=None, error=False):
        self.identity, self.error = identity, error

    def authorize_url(self, state):
        return f"https://sandbox.orcid.org/oauth/authorize?state={state}"

    def exchange_code(self, code):
        if self.error:
            raise OrcidError("boom")
        return self.identity


@pytest.fixture
def fake(monkeypatch):
    def install(**kw):
        monkeypatch.setattr(orcid, "get_client", lambda: FakeClient(**kw))

    return install


def start(client):
    resp = client.get(reverse("orcid-login"))
    assert resp.status_code == 302
    return client.session["orcid_state"]


def test_orcid_checksum():
    assert orcid.is_valid_orcid(GOOD)
    assert orcid.is_valid_orcid("0000-0002-1694-233X")
    assert not orcid.is_valid_orcid("0000-0002-1825-0098")
    assert not orcid.is_valid_orcid("nonsense")


@pytest.mark.django_db
def test_login_redirects_to_orcid_with_state(client, fake):
    fake()
    resp = client.get(reverse("orcid-login"))
    assert resp["Location"].endswith(client.session["orcid_state"])


@pytest.mark.django_db
def test_first_login_creates_account_and_requires_onboarding(client, fake):
    fake(identity=OrcidIdentity(GOOD, "Josiah Carberry"))
    state = start(client)
    resp = client.get(reverse("orcid-callback"), {"code": "c", "state": state})
    assert resp.status_code == 302 and resp["Location"] == reverse("onboarding")
    profile = Profile.objects.get(orcid=GOOD)
    assert profile.display_name == "Josiah Carberry" and not profile.onboarded
    assert not profile.user.has_usable_password()
    resp = client.post(reverse("onboarding"), {"display_name": "J C", "email": "j@example.org"})
    assert resp["Location"] == reverse("home")
    profile.refresh_from_db()
    assert profile.onboarded and profile.email == "j@example.org"


@pytest.mark.django_db
def test_returning_login_reuses_account(client, fake):
    fake(identity=OrcidIdentity(GOOD, "Other Name"))
    client.get(reverse("orcid-callback"), {"code": "c", "state": start(client)})
    client.post(reverse("onboarding"), {"display_name": "A", "email": "a@example.org"})
    client.post(reverse("logout"))
    resp = client.get(reverse("orcid-callback"), {"code": "c", "state": start(client)})
    assert resp["Location"] == reverse("home")
    assert Profile.objects.filter(orcid=GOOD).count() == 1


@pytest.mark.django_db
@pytest.mark.parametrize("params", [{"code": "c", "state": "wrong"}, {"state": "x"}, {}])
def test_callback_rejects_bad_state_or_missing_code(client, fake, params):
    fake(identity=OrcidIdentity(GOOD, "x"))
    start(client)
    assert client.get(reverse("orcid-callback"), params).status_code == 400
    assert not Profile.objects.exists()


@pytest.mark.django_db
def test_callback_without_prior_login_start_is_rejected(client, fake):
    fake(identity=OrcidIdentity(GOOD, "x"))
    assert client.get(reverse("orcid-callback"), {"code": "c", "state": ""}).status_code == 400


@pytest.mark.django_db
def test_orcid_failure_returns_400(client, fake):
    fake(error=True)
    state = start(client)
    assert client.get(reverse("orcid-callback"), {"code": "c", "state": state}).status_code == 400


def test_exchange_code_parses_token_response(monkeypatch, settings):
    import io
    import json

    settings.ORCID_CLIENT_SECRET = "test-only"  # noqa: S105
    seen = {}

    def fake_open(req, timeout):
        seen["url"] = req.full_url
        return io.StringIO(json.dumps({"orcid": GOOD, "name": "Josiah Carberry"}))

    monkeypatch.setattr(orcid.urllib.request, "urlopen", fake_open)
    ident = orcid.OrcidClient().exchange_code("abc")
    assert ident == OrcidIdentity(GOOD, "Josiah Carberry")
    assert seen["url"].endswith("/oauth/token")


def test_exchange_code_rejects_invalid_orcid(monkeypatch):
    import io

    monkeypatch.setattr(
        orcid.urllib.request, "urlopen", lambda r, timeout: io.StringIO('{"orcid": "bad"}')
    )
    with pytest.raises(OrcidError):
        orcid.OrcidClient().exchange_code("abc")


@pytest.mark.django_db
def test_onboarding_requires_login(client):
    assert client.get(reverse("onboarding")).status_code == 302
