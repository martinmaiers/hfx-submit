# ADR 0016: Start with PostgreSQL on the instance and nightly dumps

Status: Proposed

Decides open question Q12 (issue #69). Accepted by Martin Maiers on 2026-12-14.

## Context

ADR 0006 puts the app and PostgreSQL on one Lightsail instance. A managed database costs more.

## Decision

Run PostgreSQL on the instance and take nightly dumps, stored off the instance and with keys kept
separate (ADR 0008). Revisit a managed database after the MVP.

## Consequences

Lower cost and fewer services. Recovery loses up to a day of data and depends on a tested restore, so
restore needs a documented drill. The database shares the instance's capacity and failure.
