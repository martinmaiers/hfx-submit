---
inclusion: always
---

# Project management conventions

The HFX ecosystem is planned in one place: the Society for Immune Polymorphism
(SIP) organization-level GitHub Project
<https://github.com/orgs/societyforimmunepolymorphism/projects/1> (Project 1).
It is the authoritative roadmap and backlog for all four repositories. Never
create another project.

## Repository map

| Component | Issue management | Canonical source (PR target) | Personal fork (`origin`) |
|---|---|---|---|
| hfx | `societyforimmunepolymorphism/hfx` | `societyforimmunepolymorphism/hfx` | `martinmaiers/hfx` |
| hfx-tools | `societyforimmunepolymorphism/hfx-tools` | `societyforimmunepolymorphism/hfx-tools` | `martinmaiers/hfx-tools` |
| hfx-submit | `societyforimmunepolymorphism/hfx-submit` | `societyforimmunepolymorphism/hfx-submit` | `martinmaiers/hfx-submit` |
| phycus | `societyforimmunepolymorphism/phycus` | `nmdp-bioinformatics/phycus` | `martinmaiers/phycus` |

PHYCUS is the only repository where issue management and canonical source
differ. Its `sip` remote (`societyforimmunepolymorphism/phycus`) is the SIP
collaboration fork and issue tracker, not the canonical upstream.

Rules for PHYCUS:

- File and track every PHYCUS issue in `societyforimmunepolymorphism/phycus`.
- Open production-code pull requests against `nmdp-bioinformatics/phycus`.
- Reference issues with fully qualified references, for example
  `Closes societyforimmunepolymorphism/phycus#12`. A bare `#12` would resolve
  to the wrong repository. GitHub does not auto-close cross-repository issues
  when a PR merges in another organization, so close the issue by hand after
  the merge.
- Do not change the production PHYCUS deployment as part of planning work.

## Ecosystem releases versus repository milestones

These are different things. Do not mix the vocabulary.

- **Ecosystem releases R1 to R5** span all four repositories and are tracked
  in Project 1 through the `Target Release` field. Target dates are
  provisional planning objectives, not commitments.
- **Repository milestones M0, M1, M2...** are GitHub milestones inside one
  repository. Each milestone maps to the release it contributes to.

| Release | Name | Provisional target |
|---|---|---|
| R1 | Reference Data Publication | 2027-01-15 |
| R2 | Standardized Submission Process | 2027-02-15 |
| R3 | Hosted Application MVP | 2027-03-31 |
| R4 | Integrated Publication | 2027-05-31 |
| R5 | AI Agent Interoperability | 2027-06-30 |

hfx-submit milestones: M0 Foundation (R2), M1 Walking skeleton (internal step
toward R3), M2 Hosted MVP (R3).

Work proceeds in parallel across repositories and releases. The R1 NMDP
reference data publication must not depend on hfx-submit.

## Strategic goals

G1 Stable scientific data standard (hfx). G2 Complete scientific toolkit
(hfx-tools). G3 Reproducible archival workflow (hfx-tools). G4 Public
scientific discovery resource (phycus). G5 Accessible submission platform
(hfx-submit). G6 Agent-accessible ecosystem (hfx-submit, hfx-tools). G7
Scientific adoption and sustainability (all).

## Project 1 fields

| Field | Use |
|---|---|
| Status | Ideas, Ready, In progress, In review, Done |
| Goal | G1 to G7 |
| Component | hfx, hfx-tools, hfx-submit, phycus, cross-cutting |
| Target Release | R1 to R5 |
| Priority | P0 Critical, P1 High, P2 Medium, P3 Low |
| Size, Estimate | Existing fields. Size is T-shirt, Estimate is points |
| Parent issue, Sub-issues progress | Built in. Use them for workstreams |

## Issue conventions

- All substantial work has an issue in a SIP repository, added to Project 1
  with Goal, Component, Target Release and Status set.
- One parent issue per workstream (`type:parent`), with actionable sub-issues
  linked through GitHub sub-issues.
- hfx-submit labels: `workstream:*`, `type:parent`, `type:adr`,
  `type:question`, `security`.
- Do not duplicate functionality that belongs in hfx-tools. Open an hfx-tools
  issue instead.

## Pull requests

- Link the issue in the PR body (`Closes societyforimmunepolymorphism/hfx-submit#N`).
- Add the PR to Project 1.
- Branch names: `<issue-number>-<short-slug>`.
