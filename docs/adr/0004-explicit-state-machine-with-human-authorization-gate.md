# ADR 0004: Explicit state machine with human authorization gate

Status: Proposed

## Context

Submissions must be resumable and auditable, and licensing and publication need human consent.

## Decision

Model the submission as the state machine in docs/state-machine.md. A single transition service enforces guards and writes an append-only audit event. Authorization of license and publication requires a human session and is bound to a content fingerprint.

## Consequences

Clear, testable behavior and an audit trail. Agents can prepare but not approve. Editing after review voids authorization and costs the submitter a repeat review.
