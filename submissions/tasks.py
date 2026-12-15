"""procrastinate tasks (ADR 0013). Thin: each calls a step in `submissions.jobs`.

Autodiscovered by `procrastinate.contrib.django`, so this module is only imported when the queue is
installed (PostgreSQL). Enqueue through `jobs.enqueue`, which adds the per-submission lock.
"""

from procrastinate import RetryStrategy
from procrastinate.contrib.django import app

from . import jobs, pipeline

# Expected failures (Zenodo, network, a missing token) back off from 30 s: 30, 60, 120, 240 s.
RETRY = RetryStrategy(
    max_attempts=jobs.MAX_ATTEMPTS, exponential_wait=30, retry_exceptions={jobs.StepFailed}
)


@app.task(name="hfx.validate", retry=RETRY)
def validate_task(submission_id: int, request_id: str = "") -> None:
    jobs.validate_step(submission_id, request_id)


@app.task(name="hfx.archive", retry=RETRY)
def archive_task(submission_id: int, request_id: str = "") -> None:
    jobs.archive_step(submission_id, request_id)


@app.task(name="hfx.publish", retry=RETRY)
def publish_task(submission_id: int, request_id: str = "") -> None:
    jobs.publish_step(submission_id, request_id)


@app.task(name="hfx.phycus_pr", retry=RETRY)
def phycus_pr_task(submission_id: int, request_id: str = "") -> None:
    pipeline.phycus_step(submission_id, request_id)


@app.task(name="hfx.upload")
def upload_task(submission_id: int, scratch_name: str, filename: str, request_id: str = "") -> None:
    jobs.upload_step(submission_id, scratch_name, filename, request_id)


@app.periodic(cron="*/15 * * * *")
@app.task(name="hfx.cleanup_stale", queueing_lock="hfx.cleanup_stale")
def cleanup_stale_task(timestamp: int) -> None:
    jobs.cleanup_step()


@app.periodic(cron="15 3 * * *")  # 03:15 UTC; procrastinate evaluates cron in UTC
@app.task(name="hfx.reconcile", queueing_lock="hfx.reconcile")
def reconcile_task(timestamp: int) -> None:
    jobs.reconcile_step()
