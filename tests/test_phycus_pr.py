"""GitHub App auth (issue #24) and the PHYCUS pull request step (issue #35).

No test reaches GitHub. `FakeGitHub` is an in-memory opener for the few REST calls used.
Keys and tokens are made up.
"""

import base64
import hashlib
import io
import json
import re
import urllib.error
import zipfile
from urllib.parse import unquote

import pytest
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa
from django.contrib.auth import get_user_model
from django.utils import timezone

from integrations import github_app
from submissions import phycus_pr, services
from submissions.audit import AuditEvent
from submissions.models import Submission
from submissions.states import State

pytestmark = pytest.mark.django_db

INSTALL_TOKEN = "ghs_FAKE_installation_token_123"  # noqa: S105
REPO = "societyforimmunepolymorphism/phycus"
HFX_ID = "urn:hfx:acme:cohort-v1:POP1:A-B"
HFX_PATH = "submission/acme.cohort-v1.POP1.A-B.hfx"
SIDECAR_PATH = "catalog/sidecars/acme-cohort-v1.json"
DATA_SHA = "a" * 64


@pytest.fixture(scope="module")
def key():
    return rsa.generate_private_key(public_exponent=65537, key_size=2048)


@pytest.fixture
def app_env(tmp_path, key, settings):
    pem = key.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    )
    path = tmp_path / "app.pem"
    path.write_bytes(pem)
    settings.GITHUB_APP_ID = "12345"
    settings.GITHUB_APP_KEY_FILE = str(path)
    settings.GITHUB_INSTALLATION_ID = "999"
    return pem


def _blob(data):
    return hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest()  # noqa: S324


class FakeGitHub:
    def __init__(self, *, existing_on_main=None, fail_token=False):
        self.files = {"main": dict(existing_on_main or {})}
        self.branches = {"main"}
        self.prs = []
        self.calls = []
        self.fail_token = fail_token
        self.headers = []

    def _resp(self, payload, status=200):
        class R(io.BytesIO):
            def __enter__(s):
                return s

            def __exit__(s, *a):
                return False

        r = R(json.dumps(payload).encode())
        r.status = status
        return r

    def _err(self, req, code, message="nope"):
        return urllib.error.HTTPError(
            req.full_url, code, message, {}, io.BytesIO(json.dumps({"message": message}).encode())
        )

    def __call__(self, req, timeout=None):
        path = req.full_url.removeprefix(github_app.API)
        method = req.get_method()
        body = json.loads(req.data) if req.data else None
        route, _, query = path.partition("?")
        self.calls.append((method, route))
        self.headers.append(req.get_header("Authorization"))
        if route.startswith("/app/installations/") and method == "POST":
            self.token_request = body
            if self.fail_token:
                raise self._err(req, 401, f"bad credentials {INSTALL_TOKEN}")
            return self._resp({"token": INSTALL_TOKEN}, 201)
        assert req.get_header("Authorization") == f"Bearer {INSTALL_TOKEN}"
        if route == f"/repos/{REPO}":
            return self._resp({"default_branch": "main"})
        m = re.fullmatch(rf"/repos/{REPO}/git/ref/heads/(.+)", route)
        if m:
            if unquote(m[1]) not in self.branches:
                raise self._err(req, 404, "Not Found")
            return self._resp({"object": {"sha": "basesha"}})
        if route == f"/repos/{REPO}/git/refs":
            name = body["ref"].removeprefix("refs/heads/")
            self.branches.add(name)
            self.files[name] = dict(self.files["main"])
            return self._resp({}, 201)
        m = re.fullmatch(rf"/repos/{REPO}/contents/(.+)", route)
        if m:
            fpath = unquote(m[1])
            if method == "GET":
                ref = unquote(query.removeprefix("ref="))
                content = self.files.get(ref, {}).get(fpath)
                if content is None:
                    raise self._err(req, 404, "Not Found")
                return self._resp(
                    {"content": base64.b64encode(content).decode(), "sha": _blob(content)}
                )
            self.files[body["branch"]][fpath] = base64.b64decode(body["content"])
            return self._resp({}, 201)
        if route == f"/repos/{REPO}/pulls":
            if method == "GET":
                return self._resp([p for p in self.prs if p["state"] == "open"])
            number = 7 + len(self.prs)
            pr = {
                "number": number,
                "html_url": f"https://github.com/{REPO}/pull/{number}",
                "state": "open",
                **body,
            }
            self.prs.append(pr)
            return self._resp(pr, 201)
        raise AssertionError(f"unexpected call {method} {path}")


# --- GitHub App auth ---


def test_jwt_is_rs256_signed_with_the_app_id_and_a_short_lifetime(key, app_env):
    jwt = github_app.make_jwt("12345", app_env, now=1_000_000)
    head, claims, sig = jwt.split(".")

    def decode(s):
        return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))

    assert json.loads(decode(head)) == {"alg": "RS256", "typ": "JWT"}
    assert json.loads(decode(claims)) == {"iat": 999_940, "exp": 1_000_540, "iss": "12345"}
    key.public_key().verify(
        decode(sig), f"{head}.{claims}".encode(), padding.PKCS1v15(), hashes.SHA256()
    )


def test_installation_client_narrows_the_token_and_hides_it(app_env):
    gh = FakeGitHub()
    client = github_app.installation_client(opener=gh)
    assert gh.token_request == {
        "repositories": ["phycus"],
        "permissions": {"contents": "write", "pull_requests": "write"},
    }
    assert INSTALL_TOKEN not in repr(client._token) + str(client._token)
    assert gh.headers[0].startswith("Bearer ey")  # the app JWT, not the installation token


def test_missing_configuration_names_the_variables_not_values(monkeypatch):
    for name in ("APP_ID", "APP_KEY_FILE", "INSTALLATION_ID"):
        monkeypatch.delenv(f"HFX_GITHUB_{name}", raising=False)
    with pytest.raises(github_app.AppConfigError, match="HFX_GITHUB_APP_ID"):
        github_app.load_config()


def test_unreadable_key_file_is_a_config_error(settings, tmp_path):
    settings.GITHUB_APP_ID, settings.GITHUB_INSTALLATION_ID = "1", "2"
    settings.GITHUB_APP_KEY_FILE = str(tmp_path / "missing.pem")
    with pytest.raises(github_app.AppConfigError):
        github_app.installation_client(opener=FakeGitHub())


def test_error_messages_never_contain_the_token(app_env):
    with pytest.raises(github_app.GitHubError) as err:
        github_app.installation_client(opener=FakeGitHub(fail_token=True))
    assert INSTALL_TOKEN not in str(err.value) and err.value.status == 401


# --- the step ---


def make_published(*, hfx_id=HFX_ID, api_base="https://zenodo.org/api"):
    owner = get_user_model().objects.create_user("owner")
    curator = get_user_model().objects.create_user("curator")
    s = Submission.objects.create(
        owner=owner,
        state=State.PUBLISHING,
        metadata={
            "title": "T",
            "description": "D",
            "hfx": {"hfxID": hfx_id, "producer": {"name": "Ada"}},
        },
        data_reference="https://example.org/freq.csv",
        data_hashes=[{"name": "freq.csv", "sha256": DATA_SHA, "md5": "b" * 32}],
        license="CC-BY-4.0",
        step_progress={
            "zenodo": {
                "api_base": api_base,
                "record_id": 4242,
                "doi": "10.5281/zenodo.4242",
                "published": True,
            }
        },
    )
    fp = s.fingerprint()
    s.authorized_by, s.authorized_license, s.authorized_fingerprint = owner, "CC-BY-4.0", fp
    s.authorized_at = s.approved_at = timezone.now()
    s.approved_by, s.approved_fingerprint = curator, fp
    s.save()
    return s


def test_opens_a_contract_conforming_pull_request(app_env):
    s, gh = make_published(), FakeGitHub()
    result = phycus_pr.run_phycus_step(s, opener=gh)
    assert result.ok and result.created and result.pr_url.endswith("/pull/7")
    files = gh.files[f"submission/{s.pk}"]
    assert set(files) == {HFX_PATH, SIDECAR_PATH}
    with zipfile.ZipFile(io.BytesIO(files[HFX_PATH])) as zf:
        assert zf.namelist() == ["metadata.json"]  # no data, no extra members
        doc = json.loads(zf.read("metadata.json"))
    url = "https://zenodo.org/api/records/4242/files/freq.csv/content"
    assert doc["metadata"]["frequencyLocation"] == url and doc["metadata"]["hfxID"] == HFX_ID
    assert doc["metadata"]["license"]["identifier"] == "CC-BY-4.0"
    side = json.loads(files[SIDECAR_PATH])
    assert side["format"] == "phycus-catalog-sidecar-v1"
    assert side["release"]["zenodo"]["doi"] == "10.5281/zenodo.4242"
    assert side["entries"][HFX_ID]["download_url"] == url
    assert side["entries"][HFX_ID]["hfx_file"] == "acme.cohort-v1.POP1.A-B.hfx"
    pr = gh.prs[0]
    assert pr["head"] == f"submission/{s.pk}" and pr["base"] == "main"
    assert "Zenodo record: https://zenodo.org/records/4242" in pr["body"]
    assert INSTALL_TOKEN not in json.dumps(pr)
    s.refresh_from_db()
    assert s.step_progress["phycus"]["pr_url"] == result.pr_url and s.state == State.PUBLISHING


def test_a_second_run_reuses_the_pull_request_without_calling_github(app_env):
    s, gh = make_published(), FakeGitHub()
    first = phycus_pr.run_phycus_step(s, opener=gh)
    n_calls = len(gh.calls)
    second = phycus_pr.run_phycus_step(s, opener=gh)
    assert second.ok and not second.created and second.pr_url == first.pr_url
    assert len(gh.calls) == n_calls


def test_rerun_after_a_crash_before_the_pr_record_adds_no_commit_or_second_pr(app_env):
    s, gh = make_published(), FakeGitHub()
    phycus_pr.run_phycus_step(s, opener=gh)
    s.refresh_from_db()
    progress = dict(s.step_progress)
    progress["phycus"] = {k: v for k, v in progress["phycus"].items() if not k.startswith("pr_")}
    Submission.objects.filter(pk=s.pk).update(step_progress=progress)
    puts = sum(1 for c in gh.calls if c[0] == "PUT")
    again = phycus_pr.run_phycus_step(s, opener=gh)
    assert again.ok and not again.created and len(gh.prs) == 1
    assert sum(1 for c in gh.calls if c[0] == "PUT") == puts  # identical bytes, nothing rewritten


def test_an_existing_sidecar_keeps_its_other_entries(app_env):
    other = {"format": "phycus-catalog-sidecar-v1", "release": {"id": "x"}, "entries": {"o": {}}}
    gh = FakeGitHub(existing_on_main={SIDECAR_PATH: json.dumps(other).encode()})
    s = make_published()
    phycus_pr.run_phycus_step(s, opener=gh)
    side = json.loads(gh.files[f"submission/{s.pk}"][SIDECAR_PATH])
    assert set(side["entries"]) == {"o", HFX_ID}


def test_a_duplicate_hfx_id_already_in_phycus_fails_without_a_pr(app_env):
    gh = FakeGitHub(existing_on_main={HFX_PATH: b"zip"})
    s = make_published()
    result = phycus_pr.run_phycus_step(s, opener=gh)
    assert not result.ok and "duplicate hfxID" in result.error and not gh.prs
    s.refresh_from_db()
    assert s.attempt_count == 1 and "duplicate" in s.last_error


@pytest.mark.parametrize(
    "kwargs, fragment",
    [
        ({"api_base": "https://sandbox.zenodo.org/api"}, "sandbox"),
        ({"hfx_id": ""}, "hfxID"),
    ],
)
def test_unpublishable_submissions_fail_before_any_github_call(app_env, kwargs, fragment):
    s, gh = make_published(**kwargs), FakeGitHub()
    result = phycus_pr.run_phycus_step(s, opener=gh)
    assert not result.ok and fragment in result.error and gh.calls == []


def test_token_failure_is_recorded_and_the_token_is_not(app_env):
    s = make_published()
    result = phycus_pr.run_phycus_step(s, opener=FakeGitHub(fail_token=True))
    s.refresh_from_db()
    assert not result.ok and s.attempt_count == 1
    assert INSTALL_TOKEN not in s.last_error + result.error
    rows = json.dumps([e.details for e in AuditEvent.objects.filter(submission=s)], default=str)
    assert INSTALL_TOKEN not in rows


def test_the_step_refuses_without_the_authorization_gate(app_env):
    s = make_published()
    Submission.objects.filter(pk=s.pk).update(approved_by=None)
    with pytest.raises(services.GuardFailed):
        phycus_pr.run_phycus_step(s, opener=FakeGitHub())


def test_the_step_refuses_outside_publishing(app_env):
    s = make_published()
    Submission.objects.filter(pk=s.pk).update(state=State.ARCHIVED)
    with pytest.raises(services.InvalidTransition):
        phycus_pr.run_phycus_step(s, opener=FakeGitHub())
