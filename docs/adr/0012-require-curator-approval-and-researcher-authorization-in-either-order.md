# ADR 0012: Require curator approval and researcher authorization, in either order

Status: Proposed

Decides open question Q6 (issue #65). Accepted by Martin Maiers on 2026-12-14.

## Context

ADR 0004 puts a human authorization gate before archiving. The order of curator approval and
researcher authorization was open.

## Decision

Both are required before archiving, in either order, as the current state machine
(`docs/state-machine.md`) already defines. Archiving starts only when both are recorded. The proposal
still needs confirmation with SIP governance.

## Consequences

No state-machine change. Neither actor is blocked waiting for the other. If SIP governance fixes an
order, the change is a guard in the state machine, not a new design. Confirmation with SIP governance
remains outstanding.
