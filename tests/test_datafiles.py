import io
import os
import urllib.error

import pytest

from submissions import datafiles
from submissions.datafiles import DataFileError


class Resp(io.BytesIO):
    def __init__(self, body=b"", headers=None):
        super().__init__(body)
        self.headers = headers or {}

    def __enter__(self):
        return self

    def __exit__(self, *a):
        self.close()


@pytest.fixture(autouse=True)
def offline(monkeypatch, settings, tmp_path):
    """No DNS and no sockets. Hosts resolve to a public address unless a test says otherwise."""
    monkeypatch.setattr(datafiles, "_resolve", lambda host: ["93.184.216.34"])
    monkeypatch.setattr(datafiles, "_open", lambda req: pytest.fail("unexpected network call"))
    settings.HFX_UPLOAD_DIR = str(tmp_path / "up")
    settings.HFX_DATA_MAX_BYTES = 10


def serve(monkeypatch, body=b"", headers=None):
    calls = []

    def fake(req):
        calls.append(req.get_method())
        return Resp(body if req.get_method() == "GET" else b"", headers)

    monkeypatch.setattr(datafiles, "_open", fake)
    return calls


@pytest.mark.parametrize(
    "url",
    ["http://example.org/f", "ftp://example.org/f", "file:///etc/passwd", "https://u:p@x.org/"],
)
def test_url_scheme_and_credentials_refused(url):
    with pytest.raises(DataFileError):
        datafiles.validate_url(url)


def test_private_host_refused(monkeypatch):
    monkeypatch.setattr(datafiles, "_resolve", lambda h: ["10.0.0.5"])
    with pytest.raises(DataFileError, match="public"):
        datafiles.validate_url("https://internal.example/f")


def test_head_size_cap(monkeypatch):
    serve(monkeypatch, headers={"Content-Length": "11"})
    with pytest.raises(DataFileError, match="larger"):
        datafiles.check_reference("https://example.org/f.csv")


def test_head_ok_and_unknown_size(monkeypatch):
    serve(monkeypatch, headers={"Content-Length": "5"})
    assert datafiles.check_reference("https://example.org/f.csv") == 5
    serve(monkeypatch)
    assert datafiles.check_reference("https://example.org/f.csv") is None


def test_redirect_refused(monkeypatch):
    def fake(req):
        raise urllib.error.HTTPError(req.full_url, 302, "Found", {}, None)

    monkeypatch.setattr(datafiles, "_open", fake)
    with pytest.raises(DataFileError, match="redirects"):
        datafiles.check_reference("https://example.org/f.csv")


def test_hash_reference_records_sha256(monkeypatch):
    calls = serve(monkeypatch, b"hello")
    info = datafiles.hash_reference("https://example.org/a/f.csv")
    assert calls == ["HEAD", "GET"]
    assert info.name == "f.csv" and info.size == 5
    assert info.sha256 == "2cf24dba5fb0a30e26e83b2ac5b9e29e1b161e5c1fa7425e73043362938b9824"


def test_hash_reference_cap_without_content_length(monkeypatch):
    serve(monkeypatch, b"x" * 11)
    with pytest.raises(DataFileError, match="larger"):
        datafiles.hash_reference("https://example.org/f.csv")


def test_upload_deleted_after_success_and_on_error():
    with datafiles.scratch_upload([b"ab", b"cd"], "../../my data.csv") as f:
        assert f.path.read_bytes() == b"abcd"
        assert f.path.parent == datafiles.upload_dir()
        assert f.info.name == "my_data.csv" and f.info.size == 4
    assert not f.path.exists()
    with pytest.raises(RuntimeError):
        with datafiles.scratch_upload([b"ab"], "f") as g:
            raise RuntimeError
    assert not g.path.exists()


def test_upload_over_cap_leaves_nothing():
    with pytest.raises(DataFileError):
        with datafiles.scratch_upload([b"x" * 6, b"x" * 6], "f"):
            pytest.fail("not reached")
    assert list(datafiles.upload_dir().iterdir()) == []


def test_cleanup_stale(tmp_path):
    d = datafiles.upload_dir()
    d.mkdir(parents=True)
    old, new = d / "old", d / "new"
    old.write_bytes(b"x")
    new.write_bytes(b"x")
    os.utime(old, (1000, 1000))
    assert datafiles.cleanup_stale(max_age=60) == 1
    assert not old.exists() and new.exists()


def test_cleanup_missing_dir():
    assert datafiles.cleanup_stale() == 0
