# ADR 0007: Depend on HFX-tools and keep R1 independent of HFX Submit

Status: Proposed

## Context

HFX-tools already implements validation, QC and Zenodo publication, and the NMDP reference release (R1) is due before the hosted application.

## Decision

HFX Submit calls HFX-tools through a pinned dependency behind an adapter. The R1 publication is done with HFX-tools and PHYCUS directly and does not wait on HFX Submit.

## Consequences

No duplicated scientific logic. HFX Submit inherits HFX-tools release timing and API stability. Needed HFX-tools API changes are filed as hfx-tools issues.
