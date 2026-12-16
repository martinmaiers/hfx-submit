"""Zenodo connection (issue #22) and guided archival (issue #34).

No test reaches Zenodo. `FakeZenodo` is an in-memory `urllib`-style opener that `hfx_tools.api`
drives through its real `ZenodoRelease`. Tokens here are made-up strings.
"""

import base64
import hashlib
import io
import json
import urllib.error

import pytest
from django.contrib.auth import get_user_model
from django.core.exceptions import ImproperlyConfigured

from accounts import credentials  # noqa: E402
from accounts import zenodo as connections  # noqa: E402
from accounts.audit import AccountAuditEvent  # noqa: E402
from accounts.models import Profile, ZenodoConnection  # noqa: E402
from submissions import archival, services  # noqa: E402
from submissions.audit import AuditEvent  # noqa: E402
from submissions.models import Submission  # noqa: E402
from submissions.states import Actor, ActorType, State  # noqa: E402

pytestmark = pytest.mark.django_db

TOKEN = "FAKE-zenodo-token-0123456789abcdef"  # noqa: S105
KEY1 = base64.b64encode(b"1" * 32).decode()
KEY2 = base64.b64encode(b"2" * 32).decode()
DATA = b"allele,freq\nA*01:01,0.1\n"
SANDBOX = "https://sandbox.zenodo.org/api"


@pytest.fixture(autouse=True)
def keys(settings):
    settings.CREDENTIAL_KEYS = f"k1:{KEY1}"
    settings.ZENODO_TARGET = "sandbox"


class FakeZenodo:
    """Just enough of Zenodo's deposit API for ZenodoRelease: create, metadata, files, publish."""

    def __init__(self, *, bad_checksum=False, status=None):
        self.bad_checksum = bad_checksum
        self.status = status  # force an HTTP error on every call
        self.calls = []
        self.dep = None
        self.files = {}
        self.seen_tokens = set()

    def _body(self, req):
        data = req.data
        if data is None:
            return b""
        return data.read() if hasattr(data, "read") else data

    def _resp(self, payload):
        class Resp(io.BytesIO):
            status = 200

            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

        return Resp(b"" if payload is None else json.dumps(payload).encode())

    def _dep_json(self):
        return {**self.dep, "links": {"bucket": f"{SANDBOX}/files/b1"}}

    def __call__(self, req, timeout=None):
        self.seen_tokens.add(req.get_header("Authorization"))
        path = req.full_url.removeprefix(SANDBOX)
        self.calls.append((req.get_method(), path))
        if self.status:
            raise urllib.error.HTTPError(req.full_url, self.status, "x", {}, io.BytesIO(b"{}"))
        method, body = req.get_method(), self._body(req)
        if (method, path) == ("GET", "/deposit/depositions?size=100&page=1"):
            return self._resp([])
        if (method, path) == ("POST", "/deposit/depositions"):
            self.dep = {"id": 1, "submitted": False, "metadata": {}, "state": "unsubmitted"}
            return self._resp(self._dep_json())
        if (method, path) == ("GET", "/deposit/depositions/1"):
            return self._resp(self._dep_json())
        if (method, path) == ("PUT", "/deposit/depositions/1"):
            meta = json.loads(body)["metadata"]
            self.dep["metadata"] = {**meta, "prereserve_doi": {"doi": "10.5072/zenodo.1"}}
            return self._resp(self._dep_json())
        if method == "PUT" and path.startswith("/files/b1/"):
            name = req.full_url.rsplit("/", 1)[1]
            md5 = hashlib.md5(body, usedforsecurity=False).hexdigest()
            self.files[name] = {"id": f"f-{name}", "filename": name, "filesize": len(body),
                                "checksum": "0" * 32 if self.bad_checksum else md5}  # fmt: skip
            return self._resp({"checksum": self.files[name]["checksum"]})
        if (method, path) == ("GET", "/deposit/depositions/1/files"):
            return self._resp(list(self.files.values()))
        if (method, path) == ("POST", "/deposit/depositions/1/actions/publish"):
            self.dep.update(submitted=True, doi="10.5072/zenodo.1", record_id=1, state="done")
            return self._resp(self._dep_json())
        if (method, path) == ("GET", "/records/1"):
            return self._resp({"conceptdoi": "10.5072/zenodo.0", "conceptrecid": "0"})
        if method == "DELETE" and path.startswith("/deposit/depositions/1/files/"):
            self.files = {k: v for k, v in self.files.items() if v["id"] != path.rsplit("/", 1)[1]}
            return self._resp(None)
        raise AssertionError(f"unexpected Zenodo call {method} {path}")

    def count(self, method, path):
        return self.calls.count((method, path))


def fake_fetch(sub, dest):
    (dest / "freq.csv").write_bytes(DATA)
    return ["freq.csv"]


@pytest.fixture
def owner():
    user = get_user_model().objects.create_user("owner")
    Profile.objects.create(user=user, orcid="0000-0002-1825-0097", display_name="Ada Owner")
    return user


def researcher(user):
    return Actor(ActorType.RESEARCHER, str(user.pk), human_session=True)


def make_authorized(owner, state=State.AUTHORIZED):
    curator, _ = get_user_model().objects.get_or_create(username="curator")
    s = Submission.objects.create(
        owner=owner,
        state=state,
        metadata={"title": "T", "description": "D", "hfx": {"producer": {"name": "Ada"}}},
        data_reference="https://example.org/freq.csv",
        data_hashes=[{"name": "freq.csv", "sha256": hashlib.sha256(DATA).hexdigest()}],
        license="CC0-1.0",
    )
    fp = s.fingerprint()
    s.authorized_by, s.authorized_license, s.authorized_fingerprint = owner, "CC0-1.0", fp
    s.approved_by, s.approved_fingerprint = curator, fp
    s.save()
    return s


# --- credentials helper ---


def test_encrypt_round_trip_hides_plaintext_and_binds_owner():
    blob, key_id = credentials.encrypt(credentials.Secret(TOKEN), owner_id=1, provider="zenodo")
    assert TOKEN.encode() not in blob and key_id == "k1"
    got = credentials.decrypt(blob, key_id, owner_id=1, provider="zenodo")
    assert got.reveal() == TOKEN and TOKEN not in repr(got) + str(got)
    with pytest.raises(credentials.CredentialError):
        credentials.decrypt(blob, key_id, owner_id=2, provider="zenodo")


def test_rotation_new_key_encrypts_old_key_still_decrypts(settings):
    blob, key_id = credentials.encrypt(credentials.Secret(TOKEN), owner_id=1, provider="zenodo")
    settings.CREDENTIAL_KEYS = f"k2:{KEY2},k1:{KEY1}"
    assert credentials.decrypt(blob, key_id, owner_id=1, provider="zenodo").reveal() == TOKEN
    assert credentials.encrypt(credentials.Secret("x"), owner_id=1, provider="zenodo")[1] == "k2"
    settings.CREDENTIAL_KEYS = f"k2:{KEY2}"
    with pytest.raises(credentials.CredentialError):
        credentials.decrypt(blob, key_id, owner_id=1, provider="zenodo")


@pytest.mark.parametrize(
    "value", ["", "k1:not-base64!", f"k1:{base64.b64encode(b'short').decode()}"]
)
def test_bad_key_configuration_fails_without_echoing_it(settings, value):
    settings.CREDENTIAL_KEYS = value
    with pytest.raises(ImproperlyConfigured) as err:
        credentials.encrypt(credentials.Secret(TOKEN), owner_id=1, provider="zenodo")
    assert "not-base64" not in str(err.value)


# --- connection ---


def test_connect_encrypts_defaults_to_sandbox_and_audits_without_the_token(owner):
    conn = connections.connect(owner, researcher(owner), f"  {TOKEN} ")
    assert conn.target == "sandbox" and conn.key_id == "k1"
    assert TOKEN.encode() not in bytes(conn.ciphertext)
    assert connections.status(owner) == {
        "connected": True, "target": "sandbox", "valid": True, "method": "token",
        "oauth": False, "expires_at": None, "scope": "",
    }  # fmt: skip
    event = AccountAuditEvent.objects.get(action="credential_connected")
    assert event.details == {
        "provider": "zenodo", "key_id": "k1", "target": "sandbox", "method": "token"
    }  # fmt: skip


def test_target_comes_from_settings_and_must_be_known(owner, settings):
    settings.ZENODO_TARGET = "production"
    assert connections.connect(owner, researcher(owner), TOKEN).target == "production"
    settings.ZENODO_TARGET = "prod"
    with pytest.raises(ImproperlyConfigured):
        connections.connect(owner, researcher(owner), TOKEN)


@pytest.mark.parametrize("bad", ["", "   ", "has space inside", "x" * 201])
def test_invalid_token_is_rejected_without_echo(owner, bad):
    with pytest.raises(connections.InvalidToken) as err:
        connections.connect(owner, researcher(owner), bad)
    assert bad.strip() not in str(err.value) or not bad.strip()
    assert not ZenodoConnection.objects.exists()


def test_only_the_account_holder_manages_the_connection(owner):
    other = get_user_model().objects.create_user("other")
    with pytest.raises(PermissionError):
        connections.connect(owner, researcher(other), TOKEN)
    with pytest.raises(PermissionError):
        connections.connect(owner, Actor(ActorType.AGENT, "a", on_behalf_of=str(owner.pk)), TOKEN)


def test_replace_overwrites_and_disconnect_deletes_the_ciphertext(owner):
    connections.connect(owner, researcher(owner), TOKEN)
    connections.connect(owner, researcher(owner), TOKEN + "2")
    assert ZenodoConnection.objects.count() == 1
    assert connections.disconnect(owner, researcher(owner)) is True
    assert not ZenodoConnection.objects.exists() and connections.status(owner) == {
        "connected": False
    }
    assert AccountAuditEvent.objects.filter(action="credential_deleted").count() == 1


def test_a_copied_ciphertext_does_not_decrypt_for_another_account(owner):
    connections.connect(owner, researcher(owner), TOKEN)
    thief = get_user_model().objects.create_user("thief")
    src = ZenodoConnection.objects.get(user=owner)
    ZenodoConnection.objects.create(
        user=thief, target="sandbox", ciphertext=src.ciphertext, key_id=src.key_id
    )
    system = Actor(ActorType.SYSTEM, "t")
    with pytest.raises(credentials.CredentialError):
        connections.token_for_archival(thief, system)


# --- archival ---


def archive_and_publish(sub, fake):
    kw = {"fetch": fake_fetch, "opener": fake}
    sub = archival.archive(sub, **kw)
    return archival.publish_record(sub, **kw) if sub.state == State.ARCHIVED else sub


def test_happy_path_drafts_uploads_verifies_then_publishes(owner):
    connections.connect(owner, researcher(owner), TOKEN)
    sub, fake = make_authorized(owner), FakeZenodo()
    sub = archival.archive(sub, fetch=fake_fetch, opener=fake)
    assert sub.state == State.ARCHIVED and not fake.dep["submitted"]
    assert sub.step_progress["zenodo"]["deposition_id"] == 1
    assert fake.files["freq.csv"]["filesize"] == len(DATA)
    sub = archival.publish_record(sub, fetch=fake_fetch, opener=fake)
    assert sub.state == State.PUBLISHING
    z = sub.step_progress["zenodo"]
    assert z["published"] is True and z["doi"] == "10.5072/zenodo.1" and z["record_id"] == 1
    assert fake.count("POST", "/deposit/depositions") == 1
    assert fake.seen_tokens == {f"Bearer {TOKEN}"}


def test_token_never_reaches_progress_errors_or_audit(owner):
    connections.connect(owner, researcher(owner), TOKEN)
    sub = make_authorized(owner)
    archive_and_publish(sub, FakeZenodo())
    bad = make_authorized(owner)
    archival.archive(bad, fetch=fake_fetch, opener=FakeZenodo(bad_checksum=True))
    dump = " ".join(
        [str(list(Submission.objects.values())), str(list(AuditEvent.objects.values())),
         str(list(AccountAuditEvent.objects.values()))]
    )  # fmt: skip
    assert TOKEN not in dump
    assert connections.status(owner).keys() == {
        "connected", "target", "valid", "method", "oauth", "expires_at", "scope"
    }  # fmt: skip


@pytest.mark.parametrize("missing", ["authorization", "approval", "fingerprint"])
def test_nothing_runs_without_both_gates_for_the_same_fingerprint(owner, missing):
    connections.connect(owner, researcher(owner), TOKEN)
    sub, fake = make_authorized(owner), FakeZenodo()
    if missing == "authorization":
        sub.authorized_by = None
    elif missing == "approval":
        sub.approved_by = None
    else:
        sub.metadata = {**sub.metadata, "title": "changed after approval"}
    sub.save()
    with pytest.raises(services.GuardFailed):
        archival.archive(sub, fetch=fake_fetch, opener=fake)
    assert fake.calls == [] and Submission.objects.get(pk=sub.pk).state == State.AUTHORIZED


def test_publish_rechecks_the_gates_and_needs_a_verified_draft(owner):
    connections.connect(owner, researcher(owner), TOKEN)
    sub = make_authorized(owner, State.ARCHIVED)
    with pytest.raises(services.GuardFailed, match="no verified draft"):
        archival.publish_record(sub, fetch=fake_fetch, opener=FakeZenodo())
    sub.approved_fingerprint = "0" * 64
    sub.save()
    with pytest.raises(services.GuardFailed, match="does not match"):
        archival.publish_record(sub, fetch=fake_fetch, opener=FakeZenodo())


def test_checksum_mismatch_fails_then_resumes_on_the_same_deposition(owner):
    connections.connect(owner, researcher(owner), TOKEN)
    sub = make_authorized(owner)
    sub = archival.archive(sub, fetch=fake_fetch, opener=FakeZenodo(bad_checksum=True))
    assert sub.state == State.ARCHIVING and sub.attempt_count == 1
    assert "checksum" in sub.last_error and TOKEN not in sub.last_error
    assert sub.step_progress["zenodo"]["deposition_id"] == 1
    good = FakeZenodo()
    good.dep = {"id": 1, "submitted": False, "metadata": {}, "state": "unsubmitted"}
    sub = archival.archive(sub, fetch=fake_fetch, opener=good)
    assert sub.state == State.ARCHIVED
    assert good.count("POST", "/deposit/depositions") == 0  # reused, no second deposition


def test_zenodo_rejecting_the_token_marks_the_connection_invalid(owner):
    connections.connect(owner, researcher(owner), TOKEN)
    sub = make_authorized(owner)
    sub = archival.archive(sub, fetch=fake_fetch, opener=FakeZenodo(status=401))
    assert sub.state == State.ARCHIVING and sub.attempt_count == 1
    assert connections.status(owner)["valid"] is False
    sub = archival.archive(sub, fetch=fake_fetch, opener=FakeZenodo())
    assert "rejected" in sub.last_error and sub.attempt_count == 2


def test_missing_connection_and_wrong_target_are_recorded_not_raised(owner, settings):
    sub = archival.archive(make_authorized(owner), fetch=fake_fetch, opener=FakeZenodo())
    assert "not connected" in sub.last_error
    connections.connect(owner, researcher(owner), TOKEN)
    settings.ZENODO_TARGET = "production"
    sub = archival.archive(sub, fetch=fake_fetch, opener=FakeZenodo())
    assert "sandbox, not the configured target" in sub.last_error


def test_changed_data_after_the_draft_is_refused(owner):
    connections.connect(owner, researcher(owner), TOKEN)
    sub = archival.archive(make_authorized(owner), fetch=fake_fetch, opener=FakeZenodo())

    def other_fetch(s, dest):
        (dest / "freq.csv").write_bytes(DATA + b"x")
        return ["freq.csv"]

    sub = archival.publish_record(sub, fetch=other_fetch, opener=FakeZenodo())
    assert sub.state == State.PUBLISHING and "changed since" in sub.last_error
    assert "published" not in sub.step_progress["zenodo"]


# --- fetching ---


class FakeHttp(io.BytesIO):
    """Stands in for a urllib opener: calling it returns a readable context manager."""

    def __init__(self, data):
        super().__init__(data)
        self._data = data

    def __call__(self, url, timeout=None):
        return FakeHttp(self._data)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def test_download_checks_hashes_and_refuses_non_https(owner, tmp_path):
    sub = make_authorized(owner)
    assert archival.download_files(sub, tmp_path, opener=FakeHttp(DATA)) == ["freq.csv"]
    with pytest.raises(archival.FetchError, match="authorized hashes"):
        archival.download_files(sub, tmp_path, opener=FakeHttp(DATA + b"x"))
    sub.data_reference = "http://example.org/freq.csv"
    with pytest.raises(archival.FetchError, match="https"):
        archival.download_files(sub, tmp_path)
    sub.data_reference = "https://127.0.0.1/freq.csv"
    with pytest.raises(archival.FetchError, match="public"):
        archival.download_files(sub, tmp_path)
    sub.data_hashes = [{"name": "../x", "sha256": "0" * 64}]
    with pytest.raises(archival.FetchError, match="plain name"):
        archival.download_files(sub, tmp_path, opener=FakeHttp(DATA))
