"""Background steps and how they are enqueued (ADR 0013, issue #94).

The step functions here are plain Python and import without procrastinate. `submissions.tasks`
wraps them as procrastinate tasks when the queue is installed (PostgreSQL). `enqueue` defers the
task, or runs the step inline when the queue is unavailable or `HFX_TASKS_EAGER` is set (the SQLite
dev fallback and the test suite).

Every step re-reads the submission, is idempotent, and resumes from `step_progress`. An expected
failure is recorded by the service (`record_failure`) and re-raised as `StepFailed` so the queue's
retry policy runs it again. Unexpected exceptions propagate to the same policy.
"""

import logging
import re

from django.apps import apps
from django.conf import settings
from django.db import transaction

from . import datafiles, pipeline, services, validation
from .models import Submission
from .states import Actor, ActorType, State

log = logging.getLogger(__name__)

MAX_ATTEMPTS = 5
UPLOAD_STEP = "upload"
SYSTEM = Actor(ActorType.SYSTEM, "task:upload")
SCRATCH_NAME = re.compile(r"^up-[A-Za-z0-9_]+\.part$")  # what datafiles.scratch_upload writes


class StepFailed(Exception):  # noqa: N818
    """A step recorded a failure and stays in its state. The queue retries it."""


def lock_for(submission_id: int) -> str:
    """One running job per submission: procrastinate serializes jobs that share a lock."""
    return f"submission-{submission_id}"


def _retry_if_failed(result: Submission) -> None:
    if result.last_error and State(result.state) in services.SYSTEM_STATES:
        raise StepFailed(result.last_error)


def _get(submission_id: int) -> Submission:
    return Submission.objects.get(pk=submission_id)


def validate_step(submission_id: int, request_id: str = "") -> None:
    s = _get(submission_id)
    if State(s.state) != State.VALIDATING:
        return  # already done, or the submitter changed it: nothing to do
    _retry_if_failed(validation.run_validation(s, request_id=request_id))


def archive_step(submission_id: int, request_id: str = "") -> None:
    s = _get(submission_id)
    if State(s.state) not in (State.AUTHORIZED, State.ARCHIVING):
        return
    from . import archival  # needs `cryptography`, which not every environment has yet

    result = archival.archive(s, request_id=request_id)
    _retry_if_failed(result)
    if State(result.state) == State.ARCHIVED:
        pipeline.enqueue_next(result, request_id=request_id)  # publish


def publish_step(submission_id: int, request_id: str = "") -> None:
    s = _get(submission_id)
    if State(s.state) not in (State.ARCHIVED, State.PUBLISHING):
        return
    from . import archival

    result = archival.publish_record(s, request_id=request_id)
    _retry_if_failed(result)
    if State(result.state) == State.PUBLISHING and pipeline.zenodo_published(result):
        pipeline.enqueue_next(result, request_id=request_id)  # phycus_pr, once that step exists


def upload_step(submission_id: int, scratch_name: str, filename: str, request_id: str = "") -> None:
    """Hash an upload that the web process left in the scratch directory, then delete it.

    The hashes go to `step_progress["upload"]` (once; a repeat is a no-op) and the file is removed
    whatever happens. shortcut: no upload form exists yet, so nothing enqueues this. When one
    does, it must write the file under `scratch_name` on the volume shared with the worker.
    """
    if not SCRATCH_NAME.match(scratch_name):
        raise ValueError("not a scratch file name")
    path = datafiles.upload_dir() / scratch_name
    try:
        s = _get(submission_id)
        if UPLOAD_STEP in s.step_progress or not path.is_file():
            return  # already processed (a retry after a crash), or nothing to read
        with path.open("rb") as fh:
            chunks = iter(lambda: fh.read(datafiles.CHUNK), b"")
            info = datafiles._digest(chunks, datafiles.safe_name(filename), datafiles.max_bytes())
        data = {**info.to_hash_entry(), "size": info.size}
        services.record_step_progress(s, SYSTEM, UPLOAD_STEP, data, request_id=request_id)
    finally:
        path.unlink(missing_ok=True)


def cleanup_step() -> int:
    removed = datafiles.cleanup_stale()
    if removed:
        log.info("removed %d stale scratch files", removed)
    return removed


RECONCILE_SYSTEM = Actor(ActorType.SYSTEM, "task:reconcile")


def reconcile_step() -> int:
    """Nightly, report only: compare with Zenodo, log a summary, and record each mismatch in the
    submission's audit log where a curator sees it. Fixing stays a curator's call
    (`reconcile_publications --apply`). Returns the number of findings."""
    from collections import Counter

    from . import reconcile

    findings = reconcile.reconcile(apply=False)
    new = 0
    for f in findings:
        s = Submission.objects.filter(pk=f.submission_id).first()
        if s and services.record_reconcile_finding(s, RECONCILE_SYSTEM, f.kind, f.detail):
            new += 1
    kinds = dict(Counter(f.kind for f in findings))
    log.info(
        "reconcile (report only): %d finding(s), %d new, by kind %s", len(findings), new, kinds
    )
    return len(findings)


STEPS = {
    "validate": validate_step,
    "archive": archive_step,
    "publish": publish_step,
    pipeline.PHYCUS_STEP: pipeline.phycus_step,
    "upload": upload_step,
}


def queue_installed() -> bool:
    return apps.is_installed("procrastinate.contrib.django")


def eager() -> bool:
    return getattr(settings, "HFX_TASKS_EAGER", False) or not queue_installed()


def enqueue(step: str, submission_id: int, *, request_id: str = "", **kwargs) -> None:
    """Run `step` through the queue after the current transaction commits, or inline if eager."""
    if eager():
        try:
            STEPS[step](submission_id, request_id=request_id, **kwargs)
        except StepFailed as exc:
            log.warning("step %s failed for submission %s: %s", step, submission_id, exc)
        return
    from . import tasks

    task = getattr(tasks, f"{step}_task").configure(lock=lock_for(submission_id))
    transaction.on_commit(
        lambda: task.defer(submission_id=submission_id, request_id=request_id, **kwargs)
    )


def run_worker_startup() -> int:
    """Called when a procrastinate worker process starts: clear scratch files a crash left."""
    return cleanup_step()
