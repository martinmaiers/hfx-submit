"""Background steps and the queue (issue #94). Step tests run inline on any database. Queue tests
need procrastinate, which is installed only on PostgreSQL (CI), and skip cleanly on SQLite."""

import pytest
from django.apps import apps
from django.contrib.auth import get_user_model

from submissions import datafiles, jobs, services
from submissions.models import Submission
from submissions.states import State

pytestmark = pytest.mark.django_db
needs_queue = pytest.mark.skipif(
    not apps.is_installed("procrastinate.contrib.django"),
    reason="procrastinate needs PostgreSQL",
)


@pytest.fixture
def s():
    owner = get_user_model().objects.create_user("owner")
    return Submission.objects.create(
        owner=owner,
        state=State.VALIDATING,
        metadata={"title": "T", "description": "D"},
        data_reference="https://example.org/d.tsv",
        license="CC0-1.0",
    )


def test_steps_ignore_a_submission_in_another_state(s):
    Submission.objects.filter(pk=s.pk).update(state=State.DRAFT)
    for step in (jobs.validate_step, jobs.archive_step, jobs.publish_step):
        step(s.pk)  # no error, no change
    assert Submission.objects.get(pk=s.pk).state == State.DRAFT


def test_validate_step_failure_raises_for_retry_and_keeps_state(s, monkeypatch):
    def fail(sub, request_id=""):
        return services.record_failure(sub, jobs.SYSTEM, "adapter down")

    monkeypatch.setattr(jobs.validation, "run_validation", fail)
    with pytest.raises(jobs.StepFailed):
        jobs.validate_step(s.pk)
    s.refresh_from_db()
    assert (s.state, s.attempt_count, s.last_error) == (State.VALIDATING, 1, "adapter down")


def test_eager_enqueue_swallows_step_failure(s, monkeypatch):
    monkeypatch.setitem(
        jobs.STEPS, "validate", lambda *a, **k: (_ for _ in ()).throw(jobs.StepFailed("x"))
    )
    jobs.enqueue("validate", s.pk)  # does not raise


def test_upload_step_hashes_once_and_deletes_the_file(s, settings, tmp_path):
    settings.HFX_UPLOAD_DIR = str(tmp_path)
    (tmp_path / "up-abc.part").write_bytes(b"hello")
    jobs.upload_step(s.pk, "up-abc.part", "../my data.tsv")
    s.refresh_from_db()
    assert s.step_progress["upload"]["name"] == "my_data.tsv"
    assert s.step_progress["upload"]["size"] == 5
    assert not (tmp_path / "up-abc.part").exists()
    jobs.upload_step(s.pk, "up-abc.part", "again.tsv")  # a retry is a no-op
    s.refresh_from_db()
    assert s.step_progress["upload"]["name"] == "my_data.tsv"


def test_upload_step_rejects_a_path(s):
    with pytest.raises(ValueError):
        jobs.upload_step(s.pk, "../etc/passwd", "x")


def test_worker_startup_removes_stale_scratch_files(settings, tmp_path):
    settings.HFX_UPLOAD_DIR = str(tmp_path)
    old = tmp_path / "up-old.part"
    old.write_bytes(b"x")
    import os

    os.utime(old, (0, 0))
    assert jobs.run_worker_startup() == 1
    assert datafiles.upload_dir() == tmp_path


@needs_queue
def test_enqueue_defers_a_locked_job(s, settings, django_capture_on_commit_callbacks):
    from procrastinate import testing
    from procrastinate.contrib.django import app

    from submissions import tasks

    settings.HFX_TASKS_EAGER = False
    connector = testing.InMemoryConnector()
    with app.replace_connector(connector):
        with django_capture_on_commit_callbacks(execute=True):
            jobs.enqueue("validate", s.pk, request_id="r1")
    (job,) = connector.jobs.values()
    assert job["task_name"] == "hfx.validate"
    assert job["lock"] == f"submission-{s.pk}"
    assert job["args"] == {"submission_id": s.pk, "request_id": "r1"}
    assert tasks.validate_task.retry_strategy.max_attempts == jobs.MAX_ATTEMPTS


@needs_queue
def test_cleanup_is_periodic():
    from procrastinate.contrib.django import app

    assert any(
        t.task.name == "hfx.cleanup_stale" for t in app.periodic_registry.periodic_tasks.values()
    )


@needs_queue
def test_reconcile_is_periodic_at_0315_utc():
    from procrastinate.contrib.django import app

    tasks = [
        t for t in app.periodic_registry.periodic_tasks.values() if t.task.name == "hfx.reconcile"
    ]
    assert len(tasks) == 1 and tasks[0].cron == "15 3 * * *"
