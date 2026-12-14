# Prioritized MVP backlog

Status: proposed (issue #14). The live backlog is Project 1. This file is a snapshot at 2026-12-14.
Priorities are P0 (blocks a release) to P3. Releases R1 to R5 are provisional.

## R1 Reference Data Publication (2027-01-15), independent of HFX Submit

| Issue | Priority |
|---|---|
| hfx-tools#13 NMDP untrimmed data on Zenodo (parent) | P0 |
| hfx-tools#14 Merge PRs #11 and #12 | P0 |
| hfx-tools#15 Publish to Zenodo (approval-gated) | P0 |
| hfx-tools#16 HFX archives referencing the published data | P0 |
| phycus#2 Modernized catalog (parent), phycus#3, #4, #5 | P1 |

## R2 Standardized Submission Process (2027-02-15)

| Issue | Priority |
|---|---|
| hfx-submit#4 to #14 foundation (this milestone M0) | P1, #10 is P2 |
| hfx-tools#17 Reusable pipeline, #18 stable API, #19 manifest format | P1 |
| hfx-tools#20 Contributor docs and worked examples, #21 curator CLI | P1 |

## R3 Hosted Application MVP (2027-03-31)

Order of build. M1 is the internal walking skeleton: accounts, one submission through the state machine and the API.

| Order | Issue | Priority |
|---|---|---|
| 1 | hfx-submit#16 transitions, #17 audit log, #18 permissions, #19 resume | P1 |
| 2 | #39 DRF skeleton shared with HTMX | P1 |
| 3 | #21 ORCID login, #25 secrets policy | P1 |
| 4 | #27 wizard skeleton, #28 data references, #29 HFX-tools validation | P1 |
| 5 | #30 human authorization step | P1 |
| 6 | #22 Zenodo connection, #34 guided Zenodo workflow | P1 |
| 7 | #31 batch submission | P2 |
| 8 | #47 container config, #48 backups, #49 provision (approval) | P1, P2, P1 |

## R4 Integrated Publication (2027-05-31)

#23 Zenodo OAuth (P2), #24 GitHub App (P1), #32 curator dashboard (P1), #35 PHYCUS PR creation (P1),
#36 coordinated publication (P1), #37 reconciliation (P2), phycus#6 intake of submission PRs (P1).

## R5 AI Agent Interoperability (2027-06-30)

#40 OpenAPI (P1), #41 agent authentication (P1), #42 CLI (P2), #44 MCP server (P2), #45 agent examples (P2).
Goal G6. The API architecture is built from M1, so R5 stabilizes and documents it.

## Goals

G5 accessible submission platform: R2 to R4 items above. G6 agent-accessible ecosystem: #39 to #45.
G7 adoption and sustainability: R1 publication, contributor documentation and deployment.
