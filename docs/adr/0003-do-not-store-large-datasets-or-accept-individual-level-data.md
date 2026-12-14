# ADR 0003: Do not store large datasets or accept individual-level data

Status: Proposed

## Context

Frequency datasets can reach hundreds of megabytes, and individual-level genetic data carries privacy obligations. Zenodo already provides storage and DOIs.

## Decision

Reference or stream frequency data, validate it through HFX-tools, store only metadata, hashes and QC summaries, and delete temporary uploads. Reject input that appears individual-level.

## Consequences

Low storage cost and reduced privacy risk. The application cannot re-validate later without the source being available. Detection of individual-level data is heuristic (open question Q4).
