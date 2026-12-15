"""Open the PHYCUS pull request for a published Zenodo record (issues #24, #35, ADR 0015).

`run_phycus_step(submission)` runs inside `publishing`, after `archival.publish_record` made the
Zenodo record public. It builds one lightweight HFX archive (`metadata.json` only, with an https
`frequencyLocation` on the public Zenodo record) and the catalog sidecar, pushes them to the branch
`submission/<id>` of the PHYCUS repository and opens a pull request. The files follow the PHYCUS
intake contract: paths `submission/<name>.hfx` and `catalog/sidecars/<name>.json` only, no data,
unique `hfxID`. The step never merges, labels or approves.

Idempotent: the branch, the files and the pull request are looked up before they are created, the
archive bytes are deterministic, and the pull request is recorded with
`services.record_step_progress`. A second call returns the same pull request. A failure that
retrying may fix is recorded with `services.record_failure` and returned (`ok=False`).
Unexpected exceptions propagate so the worker's retry policy applies.

The step does not move the submission to `published`. The caller does that after `ok=True`.
"""

import base64
import hashlib
import io
import json
import re
import urllib.parse
import zipfile
from dataclasses import dataclass

from integrations import github_app
from submissions import archival, services
from submissions.hfx_metadata import build_document
from submissions.models import Submission
from submissions.states import Actor, ActorType, State

SYSTEM = Actor(ActorType.SYSTEM, "task:phycus-pr")
STEP = "phycus"
MAX_HFX_BYTES = 256 * 1024  # intake contract
SAFE_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
SHA256 = re.compile(r"^[0-9a-f]{64}$")
ZENODO_HOST = "zenodo.org"
COMMIT_MESSAGE = "Add {name} (hfx-submit submission {pk})"


class PhycusError(Exception):
    """The submission cannot be turned into a contract-conforming pull request."""


@dataclass(frozen=True)
class PhycusResult:
    ok: bool
    created: bool = False  # True when this call opened the pull request
    pr_number: int | None = None
    pr_url: str = ""
    branch: str = ""
    error: str = ""


# --- building the files ---


def _parts(hfx_id: str) -> list[str]:
    """`urn:hfx:<producer>:<release>:<population>:<loci>` split, or [] for another shape."""
    parts = hfx_id.split(":")
    if (
        len(parts) == 6
        and parts[:2] == ["urn", "hfx"]
        and all(SAFE_NAME.match(p) for p in parts[2:])
    ):
        return parts[2:]
    return []


def _names(submission: Submission, hfx_id: str) -> tuple[str, str]:
    p = _parts(hfx_id)
    if p:
        return ".".join(p) + ".hfx", f"{p[0]}-{p[1]}.json"
    return f"hfx-submit-{submission.pk}.hfx", f"hfx-submit-{submission.pk}.json"


def zenodo_urls(progress: dict, file_name: str) -> tuple[str, str]:
    """(file URL, record URL) on the public Zenodo record. Sandbox records are refused."""
    api_base = progress.get("api_base") or f"https://{ZENODO_HOST}/api"
    host = urllib.parse.urlsplit(api_base).hostname
    if host != ZENODO_HOST:
        raise PhycusError("only records on zenodo.org go to PHYCUS, not the sandbox")
    record_id = progress.get("record_id")
    if not (progress.get("published") and record_id and progress.get("doi")):
        raise PhycusError("the Zenodo record is not published")
    quoted = urllib.parse.quote(file_name, safe="")
    return (
        f"https://{ZENODO_HOST}/api/records/{record_id}/files/{quoted}/content",
        f"https://{ZENODO_HOST}/records/{record_id}",
    )


def _json_bytes(doc: dict) -> bytes:
    return (json.dumps(doc, indent=2, sort_keys=True, ensure_ascii=False) + "\n").encode()


def build_hfx(document: dict) -> bytes:
    """Deterministic zip with `metadata.json` only (no data). Same input, same bytes."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        info = zipfile.ZipInfo("metadata.json", date_time=(1980, 1, 1, 0, 0, 0))
        info.compress_type = zipfile.ZIP_DEFLATED
        info.external_attr = 0o644 << 16
        zf.writestr(info, _json_bytes(document))
    return buf.getvalue()


@dataclass(frozen=True)
class Plan:
    hfx_id: str
    hfx_path: str
    hfx_bytes: bytes
    sidecar_path: str
    entry: dict
    release: dict
    branch: str
    record_url: str
    data_file: str


def build_plan(submission: Submission, progress: dict) -> Plan:
    hfx = submission.metadata.get("hfx") or {}
    hfx_id = hfx.get("hfxID")
    if not isinstance(hfx_id, str) or not hfx_id:
        raise PhycusError("metadata.hfxID is required")
    if len(submission.data_hashes) != 1:
        raise PhycusError("exactly one data file per submission is supported")
    data = submission.data_hashes[0]
    data_file, sha256 = str(data.get("name", "")), str(data.get("sha256", ""))
    if not SAFE_NAME.match(data_file) or not SHA256.match(sha256):
        raise PhycusError("the data file needs a plain name and a lowercase sha256")
    if not submission.license:
        raise PhycusError("a license is required")

    file_url, record_url = zenodo_urls(progress, data_file)
    document = build_document(submission)
    document["metadata"]["frequencyLocation"] = file_url  # https, no credentials
    hfx_bytes = build_hfx(document)
    if len(hfx_bytes) > MAX_HFX_BYTES:
        raise PhycusError("the HFX archive exceeds 256 KiB")

    hfx_name, sidecar_name = _names(submission, hfx_id)
    parts = _parts(hfx_id)
    entry = {
        "hfx_file": hfx_name,
        "data_file": data_file,
        "download_url": file_url,
        "sha256": sha256,
    }
    if data.get("md5"):
        entry["md5"] = data["md5"]
    if parts:
        entry["population"] = parts[2]
        entry["loci"] = parts[3].split("-")
    release = {
        "id": f"{parts[1]}" if parts else f"hfx-submit-{submission.pk}",
        "producer": parts[0] if parts else "",
        "version": str(submission.metadata.get("version") or "1"),
        "title": str(submission.metadata.get("title", "")),
        "license": submission.license.lower(),
        "publication_date": (submission.approved_at or submission.updated_at).date().isoformat(),
        "zenodo": {
            "record_id": progress["record_id"],
            "doi": progress["doi"],
            "record_url": record_url,
            **({"concept_doi": progress["concept_doi"]} if progress.get("concept_doi") else {}),
        },
    }
    return Plan(
        hfx_id=hfx_id,
        hfx_path=f"submission/{hfx_name}",
        hfx_bytes=hfx_bytes,
        sidecar_path=f"catalog/sidecars/{sidecar_name}",
        entry=entry,
        release=release,
        branch=f"submission/{submission.pk}",
        record_url=record_url,
        data_file=data_file,
    )


def pr_body(submission: Submission, plan: Plan, progress: dict) -> str:
    """The body lines of the intake contract, section 6. No tokens, no data."""
    when = lambda d: d.date().isoformat() if d else "not recorded"  # noqa: E731
    return "\n".join(
        [
            f"Submission: hfx-submit submission {submission.pk}",
            f"Zenodo record: {plan.record_url}  (DOI {progress['doi']})",
            f"Release: {plan.release['id']}",
            f"License: {submission.license}  (chosen by the data owner)",
            f"Researcher authorization: recorded {when(submission.authorized_at)}, "
            f"curator approval: recorded {when(submission.approved_at)}, "
            f"fingerprint {submission.approved_fingerprint}",
            f"Files: {plan.hfx_path}, {plan.sidecar_path}",
            "Checks: hfx-tools validation ok, individual-level data attestation recorded",
            "",
            "Opened by the hfx-submit GitHub App. A maintainer reviews and merges by hand.",
        ]
    )


# --- GitHub operations ---


def _blob_sha(data: bytes) -> str:
    return hashlib.sha1(b"blob %d\0" % len(data) + data, usedforsecurity=False).hexdigest()  # noqa: S324


def _read_file(client, repo: str, path: str, ref: str):
    """(decoded bytes, blob sha) or (None, None) when the file does not exist."""
    q = urllib.parse.quote(path)
    data = client.get_or_none(f"/repos/{repo}/contents/{q}?ref={urllib.parse.quote(ref, safe='')}")
    if not data:
        return None, None
    return base64.b64decode(data.get("content", "")), data.get("sha")


def _put_file(client, repo, path, content: bytes, branch, message, existing_sha):
    body = {
        "message": message,
        "content": base64.b64encode(content).decode(),
        "branch": branch,
    }
    if existing_sha:
        body["sha"] = existing_sha
    client.request("PUT", f"/repos/{repo}/contents/{urllib.parse.quote(path)}", body)


def _sidecar_bytes(existing: bytes | None, plan: Plan) -> bytes:
    """Our entry added to the release's sidecar. An existing sidecar keeps its other entries."""
    if existing:
        try:
            doc = json.loads(existing)
        except ValueError:
            raise PhycusError(
                f"{plan.sidecar_path} on the PHYCUS branch is not valid JSON"
            ) from None
        if not isinstance(doc.get("entries"), dict) or not isinstance(doc.get("release"), dict):
            raise PhycusError(f"{plan.sidecar_path} on the PHYCUS branch has an unexpected shape")
    else:
        doc = {"format": "phycus-catalog-sidecar-v1", "release": plan.release, "entries": {}}
    doc["entries"][plan.hfx_id] = plan.entry
    return _json_bytes(doc)


def _ensure_branch(client, repo: str, branch: str, base: str) -> None:
    ref = urllib.parse.quote(branch, safe="/")
    if client.get_or_none(f"/repos/{repo}/git/ref/heads/{ref}"):
        return
    head = client.request(
        "GET", f"/repos/{repo}/git/ref/heads/{urllib.parse.quote(base, safe='/')}"
    )
    sha = head[1]["object"]["sha"]
    try:
        client.request(
            "POST", f"/repos/{repo}/git/refs", {"ref": f"refs/heads/{branch}", "sha": sha}
        )
    except github_app.GitHubError as exc:
        if exc.status != 422:  # 422: created concurrently
            raise


def _open_pr(client, repo, branch, base, title, body):
    owner = repo.split("/", 1)[0]
    head = urllib.parse.quote(f"{owner}:{branch}", safe="")
    found = client.request("GET", f"/repos/{repo}/pulls?head={head}&state=open")[1]
    if found:
        return found[0], False
    pr = client.request(
        "POST",
        f"/repos/{repo}/pulls",
        {
            "title": title,
            "head": branch,
            "base": base,
            "body": body,
            "maintainer_can_modify": False,
        },
    )[1]
    return pr, True


# --- the step ---


def _fail(submission, message, request_id, record=True):
    if record:
        services.record_failure(submission, SYSTEM, message, request_id=request_id)
    return PhycusResult(ok=False, error=message[:300])


def run_phycus_step(
    submission: Submission,
    *,
    client=None,
    opener=None,
    request_id: str = "",
    record_failure: bool = True,
) -> PhycusResult:
    """Open (or find) the PHYCUS pull request for a submission in `publishing`.

    `record_failure=False` leaves recording to the caller (`submissions.phycus`, whose pipeline
    step records the failure itself)."""
    submission = Submission.objects.get(pk=submission.pk)
    done = submission.step_progress.get(STEP, {})
    if done.get("pr_url"):
        return PhycusResult(
            ok=True, pr_number=done.get("pr_number"), pr_url=done["pr_url"], branch=done["branch"]
        )
    if submission.state != State.PUBLISHING:
        raise services.InvalidTransition(f"no PHYCUS pull request in {submission.state}")
    archival._gate(submission)  # noqa: SLF001 same gate as archival, one definition

    try:
        plan = build_plan(submission, submission.step_progress.get(archival.STEP, {}))
        cfg = github_app.load_config()
        client = client or github_app.installation_client(cfg, opener=opener)
        repo = cfg.repo
        base = client.request("GET", f"/repos/{repo}")[1]["default_branch"]

        # A different submission with this hfxID (hence this file name) is already in PHYCUS.
        on_base, _ = _read_file(client, repo, plan.hfx_path, base)
        on_branch = client.get_or_none(
            f"/repos/{repo}/git/ref/heads/{urllib.parse.quote(plan.branch, safe='/')}"
        )
        if on_base is not None and not on_branch:
            raise PhycusError(f"{plan.hfx_path} already exists in PHYCUS (duplicate hfxID)")

        _ensure_branch(client, repo, plan.branch, base)
        services.record_step_progress(
            submission,
            SYSTEM,
            STEP,
            {"branch": plan.branch, "hfx_id": plan.hfx_id},
            request_id=request_id,
        )
        message = COMMIT_MESSAGE.format(name=plan.hfx_path.split("/")[-1], pk=submission.pk)
        current, sha = _read_file(client, repo, plan.hfx_path, plan.branch)
        if current is None or _blob_sha(current) != _blob_sha(plan.hfx_bytes):
            _put_file(client, repo, plan.hfx_path, plan.hfx_bytes, plan.branch, message, sha)
        current, sha = _read_file(client, repo, plan.sidecar_path, plan.branch)
        sidecar = _sidecar_bytes(current, plan)
        if current is None or _blob_sha(current) != _blob_sha(sidecar):
            _put_file(client, repo, plan.sidecar_path, sidecar, plan.branch, message, sha)

        title = f"Add {plan.release['producer'] or 'hfx-submit'} {plan.release['id']} (1 dataset)"
        pr, created = _open_pr(
            client,
            repo,
            plan.branch,
            base,
            title,
            pr_body(submission, plan, submission.step_progress[archival.STEP]),
        )
    except (PhycusError, github_app.GitHubError) as exc:
        return _fail(submission, f"{type(exc).__name__}: {exc}", request_id, record_failure)

    services.record_step_progress(
        submission,
        SYSTEM,
        STEP,
        {"pr_number": pr["number"], "pr_url": pr["html_url"]},
        request_id=request_id,
    )
    return PhycusResult(
        ok=True, created=created, pr_number=pr["number"], pr_url=pr["html_url"], branch=plan.branch
    )
