# ADR 0009: Import HFX-tools as a library behind an adapter

Status: Proposed

Decides open question Q1 (issue #62). Accepted by Martin Maiers on 2026-12-14.

## Context

HFX Submit validates files, builds metadata and talks to Zenodo through HFX-tools (ADR 0007). It can
call HFX-tools as a Python library or run it as a subprocess.

## Decision

Import HFX-tools as a library, pinned to a released version. Wrap it in one adapter module so the
rest of the app never imports HFX-tools directly. Long jobs run in the worker (ADR 0013). If
dependency conflicts appear, switch the adapter to a subprocess. Callers do not change.

## Consequences

Calls are typed, errors are exceptions and tests can fake the adapter. HFX-tools dependencies join
the app's environment, so a version bump needs a test run. The adapter is the single place to change
if the fallback is needed.
