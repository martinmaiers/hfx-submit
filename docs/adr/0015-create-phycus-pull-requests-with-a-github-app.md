# ADR 0015: Create PHYCUS pull requests with a GitHub App with contents and pull request write

Status: Proposed

Decides open question Q8 (issue #66). Accepted by Martin Maiers on 2026-12-14.

## Context

ADR 0005 uses a GitHub App to open pull requests against PHYCUS.

## Decision

Install the app on `societyforimmunepolymorphism/phycus` with contents write and pull requests write
and no other permissions. Push a branch there and open the pull request against the default branch.
Confirm that branch protection on the default branch allows pushing a feature branch and opening a
pull request. Installation tokens are not persisted (ADR 0008).

## Consequences

The app can propose changes but cannot merge unless branch protection allows it, and it should not.
The incoming file contract is tracked in phycus issue #6 (Q9). Branch protection still needs
confirmation before R4.
