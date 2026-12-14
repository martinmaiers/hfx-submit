# ADR 0011: Detect individual-level data with layered checks and attestation

Status: Proposed

Decides open question Q4 (issue #64). Accepted by Martin Maiers on 2026-12-14.

## Context

ADR 0003 forbids individual-level genetic data. No single check can prove a file is free of it.

## Decision

Use four layers, in order:

1. Schema-level checks through HFX-tools.
2. Column-name heuristics (for example sample identifiers, genotype columns) and cardinality
   heuristics.
3. A required submitter attestation that the data is not individual-level.
4. Curator review as the backstop.

Layers 1 and 2 run before any other processing and reject or flag the submission. The attestation is
stored with the submission and audited.

## Consequences

Obvious cases are stopped early and the submitter takes explicit responsibility. Heuristics give
false positives and false negatives, so curators keep the final say and the flag rules need to be
configurable and tested.
