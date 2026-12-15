"""Frequency data without permanent storage (ADR 0010, ADR 0003).

Two routes, URL reference first:

* `check_reference` and `hash_reference` read a remote https file. Nothing is written to disk.
* `scratch_upload` streams an upload into the worker's scratch directory with a size cap and always
  deletes the file when the block exits, whether validation passed or failed. `cleanup_stale`
  removes anything left behind by a crashed worker.

The scratch directory is the worker's ephemeral volume, never the database or a persistent mount.
"""

import hashlib
import ipaddress
import os
import re
import socket
import tempfile
import time
import urllib.error
import urllib.request
from collections.abc import Iterable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit

from django.conf import settings

ALLOWED_SCHEMES = frozenset({"https"})
DEFAULT_MAX_BYTES = 100 * 1024 * 1024  # shortcut: one cap for URL reads and uploads. Split later.
DEFAULT_UPLOAD_DIR = "/tmp/hfx-uploads"  # noqa: S108  (the worker's ephemeral volume, ADR 0010)
DEFAULT_STALE_SECONDS = 3600
TIMEOUT = 15
CHUNK = 64 * 1024
USER_AGENT = "hfx-submit/1 (+https://github.com/societyforimmunepolymorphism/hfx-submit)"


class DataFileError(Exception):
    """The reference or upload is refused. The message is safe to show to the submitter."""


@dataclass(frozen=True)
class DataInfo:
    name: str
    sha256: str
    md5: str
    size: int

    def to_hash_entry(self) -> dict:
        """The shape stored in `Submission.data_hashes`."""
        return {"name": self.name, "sha256": self.sha256, "md5": self.md5}


def max_bytes() -> int:
    return int(getattr(settings, "HFX_DATA_MAX_BYTES", DEFAULT_MAX_BYTES))


def upload_dir() -> Path:
    return Path(getattr(settings, "HFX_UPLOAD_DIR", DEFAULT_UPLOAD_DIR))


def _too_big_message(cap: int) -> str:
    return (
        f"The file is larger than the {cap // (1024 * 1024)} MiB limit. Give a URL to the file "
        "instead, or upload it to Zenodo directly and give that link."
    )


# --- URL reference -------------------------------------------------------------------------


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None  # a redirect could lead to an internal host, so it is an error


def _open(request: urllib.request.Request):
    """The only network call. Tests replace it."""
    opener = urllib.request.build_opener(_NoRedirect)
    return opener.open(request, timeout=TIMEOUT)  # noqa: S310  (scheme checked by `validate_url`)


def _resolve(host: str) -> list[str]:
    return [ai[4][0] for ai in socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)]


def validate_url(url: str) -> str:
    """Allow only public https URLs. Returns the URL or raises `DataFileError`."""
    parts = urlsplit(url)
    if parts.scheme not in ALLOWED_SCHEMES:
        raise DataFileError("Use an https URL.")
    if not parts.hostname or parts.username or parts.password:
        raise DataFileError("The URL needs a host name and must not contain credentials.")
    try:
        addresses = _resolve(parts.hostname)
    except OSError:
        raise DataFileError("The host name could not be resolved.") from None
    # shortcut: resolve-then-connect leaves a DNS rebinding window. Pin the address if the
    # reference is ever fetched from a more privileged network.
    if not addresses or any(not ipaddress.ip_address(a).is_global for a in addresses):
        raise DataFileError("The URL must point to a public host.")
    return url


def _request(url: str, method: str) -> urllib.request.Request:
    return urllib.request.Request(url, method=method, headers={"User-Agent": USER_AGENT})  # noqa: S310


def _name_from_url(url: str) -> str:
    return Path(urlsplit(url).path).name or "data"


def check_reference(url: str) -> int | None:
    """HEAD the URL and enforce the size cap. Returns the size, or None if the server omits it."""
    validate_url(url)
    try:
        with _open(_request(url, "HEAD")) as resp:
            length = resp.headers.get("Content-Length")
    except urllib.error.HTTPError as exc:
        if 300 <= exc.code < 400:
            raise DataFileError("The URL redirects. Give the final address.") from None
        raise DataFileError(f"The server answered {exc.code}.") from None
    except (urllib.error.URLError, OSError):
        raise DataFileError("The URL could not be reached.") from None
    if length is None:
        return None
    try:
        size = int(length)
    except ValueError:
        return None
    if size > max_bytes():
        raise DataFileError(_too_big_message(max_bytes()))
    return size


def _digest(chunks: Iterable[bytes], name: str, cap: int) -> DataInfo:
    sha, md5, size = hashlib.sha256(), hashlib.md5(usedforsecurity=False), 0
    for chunk in chunks:
        size += len(chunk)
        if size > cap:
            raise DataFileError(_too_big_message(cap))
        sha.update(chunk)
        md5.update(chunk)
    return DataInfo(name, sha.hexdigest(), md5.hexdigest(), size)


def hash_reference(url: str) -> DataInfo:
    """Stream the URL once, record SHA-256 and MD5 and discard the bytes. The cap applies even
    when the server sent no Content-Length or a wrong one."""
    check_reference(url)
    try:
        with _open(_request(url, "GET")) as resp:

            def chunks() -> Iterator[bytes]:
                while chunk := resp.read(CHUNK):
                    yield chunk

            return _digest(chunks(), _name_from_url(url), max_bytes())
    except urllib.error.HTTPError as exc:
        raise DataFileError(f"The server answered {exc.code}.") from None
    except (urllib.error.URLError, OSError):
        raise DataFileError("The URL could not be read.") from None


# --- transient upload ----------------------------------------------------------------------

_UNSAFE = re.compile(r"[^A-Za-z0-9._-]+")


def safe_name(name: str) -> str:
    """The submitter's file name reduced to a safe base name. Only used for display and hashes,
    never as the on-disk name."""
    base = _UNSAFE.sub("_", Path(name.replace("\\", "/")).name).strip("._")
    return base[:100] or "upload"


@dataclass(frozen=True)
class ScratchFile:
    path: Path
    info: DataInfo


@contextmanager
def scratch_upload(chunks: Iterable[bytes], filename: str) -> Iterator[ScratchFile]:
    """Write an upload to the scratch directory, enforcing the cap while streaming.

    The file is deleted when the block exits, on success or on any error, and also if the cap is
    exceeded part way through. Callers validate inside the block and keep only `info`."""
    directory = upload_dir()
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    cap = max_bytes()
    fd, name = tempfile.mkstemp(prefix="up-", suffix=".part", dir=directory)
    path = Path(name)
    try:
        sha, md5, size = hashlib.sha256(), hashlib.md5(usedforsecurity=False), 0
        with os.fdopen(fd, "wb") as out:
            for chunk in chunks:
                size += len(chunk)
                if size > cap:
                    raise DataFileError(_too_big_message(cap))
                out.write(chunk)
                sha.update(chunk)
                md5.update(chunk)
        yield ScratchFile(
            path, DataInfo(safe_name(filename), sha.hexdigest(), md5.hexdigest(), size)
        )
    finally:
        path.unlink(missing_ok=True)


def cleanup_stale(max_age: int = DEFAULT_STALE_SECONDS, now: float | None = None) -> int:
    """Delete scratch files older than `max_age` seconds. Returns how many were removed.

    Run it from the worker on a schedule and at worker start-up. It touches only regular files
    directly inside the scratch directory."""
    directory = upload_dir()
    if not directory.is_dir():
        return 0
    cutoff = (time.time() if now is None else now) - max_age
    removed = 0
    for entry in directory.iterdir():
        try:
            if entry.is_file() and not entry.is_symlink() and entry.stat().st_mtime < cutoff:
                entry.unlink()
                removed += 1
        except OSError:
            continue  # raced with the owner deleting it, or not ours to delete
    return removed
