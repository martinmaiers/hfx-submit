import pytest
from django.contrib.auth import get_user_model
from django.urls import reverse

from accounts.models import Profile, Role
from integrations.hfx_tools import HfxResult
from submissions.audit import AuditEvent
from submissions.models import Submission
from submissions.states import State

HX = {"HTTP_HX_REQUEST": "true"}


class FakeAdapter:
    result = HfxResult(ok=True)

    def validate(self, metadata):
        return self.result


@pytest.fixture(autouse=True)
def fake_adapter(monkeypatch):
    """Never run HFX-tools from the wizard tests."""
    monkeypatch.setattr("submissions.validation.get_adapter", FakeAdapter)
    return FakeAdapter


@pytest.fixture
def user(db):
    u = get_user_model().objects.create_user("ada", password="x")  # noqa: S106
    Profile.objects.create(user=u, orcid="0000-0000-0000-0001")
    return u


@pytest.fixture
def client(client, user):
    client.force_login(user)
    return client


def url(s, slug):
    return reverse("wizard", args=[s.pk, slug])


def fill(client, s):
    assert client.post(url(s, "details"), {"title": "T", "description": "D"}).status_code == 302
    resp = client.post(url(s, "data"), {"data_reference": "https://example.org/f.csv"})
    assert resp.status_code == 302
    assert client.post(url(s, "license"), {"license": "CC0-1.0"}).status_code == 302


def new(client):
    resp = client.post(reverse("wizard-start"))
    assert resp.status_code == 302
    return Submission.objects.get()


def test_login_required(db, client):
    client.logout()
    assert client.post(reverse("wizard-start")).status_code == 302
    assert Submission.objects.count() == 0


def test_start_creates_draft_at_first_step(client, user):
    s = new(client)
    assert s.owner == user and s.state == State.DRAFT
    assert client.get(url(s, "details")).status_code == 200


def test_start_writes_create_audit_event(client, user):
    s = new(client)
    event = AuditEvent.objects.get(submission=s)
    assert (event.action, event.actor_type, event.actor_id) == (
        "create",
        "researcher",
        str(user.pk),
    )
    assert event.to_state == State.DRAFT


@pytest.mark.parametrize("role", [Role.CURATOR, Role.ADMINISTRATOR])
def test_start_refused_for_non_researcher(client, user, role):
    Profile.objects.filter(user=user).update(role=role)
    assert client.post(reverse("wizard-start")).status_code == 403
    assert Submission.objects.count() == 0 and AuditEvent.objects.count() == 0


def test_start_refused_without_profile(client, user):
    Profile.objects.filter(user=user).delete()
    assert client.post(reverse("wizard-start")).status_code == 403
    assert Submission.objects.count() == 0


def test_steps_persist_and_resume(client):
    s = new(client)
    client.post(url(s, "details"), {"title": "T", "description": "D"})
    s.refresh_from_db()
    assert s.metadata == {"title": "T", "description": "D"}
    # Resume lands on the first incomplete step, even in a fresh session.
    client.logout()
    client.force_login(s.owner)
    assert client.get(reverse("wizard-resume", args=[s.pk]))["Location"] == url(s, "data")


def test_cannot_skip_ahead(client):
    s = new(client)
    resp = client.get(url(s, "review"))
    assert resp.status_code == 302 and resp["Location"] == url(s, "details")


def test_invalid_input_rerenders_without_saving(client):
    s = new(client)
    resp = client.post(url(s, "details"), {"title": "", "description": "D"})
    assert resp.status_code == 422
    s.refresh_from_db()
    assert s.metadata == {}


def test_data_reference_rejects_non_http(client):
    s = new(client)
    fill(client, s)
    resp = client.post(url(s, "data"), {"data_reference": "ftp://example.org/f"})
    assert resp.status_code == 422


def test_license_must_be_configured(client):
    s = new(client)
    client.post(url(s, "details"), {"title": "T", "description": "D"})
    client.post(url(s, "data"), {"data_reference": "https://example.org/f.csv"})
    assert client.post(url(s, "license"), {"license": "Proprietary"}).status_code == 422


def test_htmx_returns_fragment_and_hx_location(client):
    s = new(client)
    page = client.get(url(s, "details"))
    frag = client.get(url(s, "details"), **HX)
    assert b"<html" in page.content and b"<html" not in frag.content
    assert b'id="wizard"' in frag.content
    resp = client.post(url(s, "details"), {"title": "T", "description": "D"}, **HX)
    assert resp["HX-Location"] == url(s, "data")


def test_submit_moves_to_validating_with_audit(client):
    s = new(client)
    fill(client, s)
    resp = client.post(url(s, "review"))
    assert resp["Location"] == reverse("wizard-done", args=[s.pk])
    s.refresh_from_db()
    assert s.state == State.READY_FOR_REVIEW
    assert AuditEvent.objects.filter(submission=s, to_state=State.VALIDATING).exists()
    assert AuditEvent.objects.filter(
        submission=s, to_state=State.READY_FOR_REVIEW, actor_type="system"
    ).exists()
    assert b"Validation passed" in client.get(resp["Location"]).content


def test_failed_validation_shows_issues_and_allows_fixing(client, fake_adapter, monkeypatch):
    monkeypatch.setattr(fake_adapter, "result", HfxResult(ok=False, errors=["schema: bad field"]))
    s = new(client)
    fill(client, s)
    resp = client.post(url(s, "review"))
    s.refresh_from_db()
    assert s.state == State.NEEDS_FIXES
    assert b"schema: bad field" in client.get(resp["Location"]).content
    client.post(url(s, "details"), {"title": "T2", "description": "D"})
    s.refresh_from_db()
    assert s.state == State.DRAFT


def test_adapter_failure_leaves_submission_validating(client, monkeypatch):
    from integrations.hfx_tools import AdapterError

    def boom(self, metadata):
        raise AdapterError("HFX-tools failed")

    monkeypatch.setattr(FakeAdapter, "validate", boom)
    s = new(client)
    fill(client, s)
    resp = client.post(url(s, "review"))
    s.refresh_from_db()
    assert s.state == State.VALIDATING and s.attempt_count == 1
    assert b"could not finish" in client.get(resp["Location"]).content


def test_not_editable_after_submit(client):
    s = new(client)
    fill(client, s)
    client.post(url(s, "review"))
    resp = client.post(url(s, "details"), {"title": "X", "description": "Y"})
    assert resp.status_code == 409
    s.refresh_from_db()
    assert s.metadata["title"] == "T"


def test_needs_fixes_edit_returns_to_draft(client):
    s = new(client)
    fill(client, s)
    Submission.objects.filter(pk=s.pk).update(state=State.NEEDS_FIXES, validation_issues=["bad"])
    assert b"bad" in client.get(url(s, "details")).content
    client.post(url(s, "details"), {"title": "T2", "description": "D"})
    s.refresh_from_db()
    assert s.state == State.DRAFT and s.metadata["title"] == "T2"


def test_other_users_submission_is_404(client, db):
    other = get_user_model().objects.create_user("bob", password="x")  # noqa: S106
    s = Submission.objects.create(owner=other)
    assert client.get(url(s, "details")).status_code == 404
    assert client.post(url(s, "details"), {"title": "a", "description": "b"}).status_code == 404
    assert client.get(reverse("wizard-resume", args=[s.pk])).status_code == 404


def test_unknown_step_404(client):
    s = new(client)
    assert client.get(url(s, "nope")).status_code == 404
