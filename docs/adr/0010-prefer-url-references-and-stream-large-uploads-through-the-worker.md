# ADR 0010: Prefer URL references and stream large uploads through the worker

Status: Proposed

Decides open question Q2 (issue #67). Accepted by Martin Maiers on 2026-12-14.

## Context

Genetic data files can be large. ADR 0003 says HFX Submit does not store large datasets. Zenodo needs
the file content in the deposition.

## Decision

Prefer URL references: the submitter gives a location and the app reads it. Where an upload to
Zenodo is needed, stream it through the worker with a configured size cap and a warning shown to the
user before it starts. Never write the file to the instance's disk or database beyond transient
buffers.

## Consequences

The instance needs no storage sized for datasets. Uploads over the cap are refused with a message that
points to a URL reference or a direct Zenodo upload. Streaming ties up a worker for the transfer, so
the worker count and timeouts need to allow for it.
