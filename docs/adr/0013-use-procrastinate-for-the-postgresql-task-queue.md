# ADR 0013: Use procrastinate for the PostgreSQL task queue

Status: Proposed

Decides open question Q3 (issue #63). The maintainer accepted the proposal to compare Django built-in
tasks and procrastinate on 2026-12-14. This ADR records the comparison and a recommendation.

## Context

Validation of large files and external calls run outside the request (`docs/architecture.md`). The
queue should use PostgreSQL so the single instance needs no extra service (ADR 0006). The project
pins Django 5.2 LTS (`pyproject.toml`), on Python 3.12 or later. Versions checked on 2026-12-14.

## Comparison

| | Django built-in tasks | procrastinate |
|---|---|---|
| Availability | `django.tasks` is new in Django 6.0. On 5.2 it needs the `django-tasks` backport (0.12.0, supports Django 4.2 and later) | 3.12.0 (released 2026-11-19), Python 3.11 or later, Django 2.2 or later through the `django` extra |
| Queue store and worker | The framework defines and enqueues tasks only. Django's docs say it provides no worker, and its built-in backends (immediate, dummy) are for development and testing | PostgreSQL is the store. It ships a worker, retries, scheduled and periodic tasks and locks |
| PostgreSQL production path | Needs a third party backend. In `django-tasks` 0.12.0 the database and RQ backends moved to the separate `django-tasks-db` and `django-tasks-rq` packages | Included. Depends on `psycopg`, which fits PostgreSQL 16 |
| Fit with the state machine | Same interface, backend swappable | Own job table and API. Tasks stay idempotent as the architecture already requires |
| Main risk | The production backend is a separate package, and the task API is new in Django 6.0 | Own API and tables. A job-table migration comes with upgrades |

## Decision

Use procrastinate, with its Django integration, as the task queue. Run its worker from the same image
as the app (`docs/deployment.md`). Keep task bodies thin and call service-layer functions (ADR 0002),
so moving to Django's tasks API later only changes the decorator and enqueue call. Revisit when the
project moves to Django 6.x and a maintained PostgreSQL backend for `django.tasks` exists.

## Consequences

The queue needs no service beyond PostgreSQL. We gain retries, locking and periodic tasks that the
built-in framework leaves to the backend. We take on a dependency with its own API and schema.
This recommendation rests on documentation and package metadata. No prototype was run, so a spike in M1
should confirm worker behavior with long-running streaming tasks (ADR 0010).
