# Submission state machine and actor responsibilities

Status: proposed (issue #7). Implementation: M1.

## Actors

| Actor | Who | Can do |
|---|---|---|
| Researcher | Authenticated human submitter (ORCID) | Create and edit own drafts, submit for validation, fix issues, **authorize license and publication**, withdraw before publishing |
| AI agent | Authenticated agent acting for a researcher (R5) | Everything a researcher can do **except** authorize. May request authorization, which the researcher must grant in the UI |
| Curator | SIP-appointed reviewer | View all submissions, return to fixes, approve or reject, trigger retries of the system steps |
| Administrator | SIP operator | Manage accounts and roles, view audit log, retry stuck steps. Cannot authorize on a researcher's behalf |
| System | Background tasks | Run validation, QC, Zenodo and PHYCUS steps. Records itself as the actor in the audit log |

## States

| State | Meaning |
|---|---|
| `draft` | Metadata and data references are being edited |
| `validating` | System runs HFX-tools validation and QC |
| `needs_fixes` | Validation failed or a curator returned it |
| `ready_for_review` | Validation passed. Awaiting researcher authorization and curator approval |
| `authorized` | Researcher authorized the license and publication, and a curator approved |
| `archiving` | System creates and verifies a Zenodo draft deposition. Nothing is public |
| `archived` | Zenodo draft verified, DOI reserved, not yet published |
| `publishing` | System publishes the Zenodo record and opens the PHYCUS pull request |
| `published` | Zenodo record is public and the PHYCUS PR has been created |
| `rejected` | Curator rejected. Terminal |
| `withdrawn` | Submitter withdrew before publishing. Terminal |

A new version of a published dataset is a new submission linked to the earlier one.

## Transitions

| From | To | Actor | Guard |
|---|---|---|---|
| draft | validating | researcher, agent | Required metadata present, data reference set |
| validating | ready_for_review | system | HFX-tools validation passes, no reject finding from the individual-level data detector (flag findings are kept in the audit details for the curator) |
| validating | needs_fixes | system | Validation failed. Issues stored |
| needs_fixes | draft | researcher, agent | |
| ready_for_review | needs_fixes | curator | Reason required |
| ready_for_review | authorized | researcher **and** curator | Researcher's recorded authorization (human session, license chosen, license and metadata-consent confirmations) and curator approval, both bound to the content fingerprint. Blocked if no license is selected. A custom license also needs explicit curator approval |
| ready_for_review | rejected | curator | Reason required |
| authorized | archiving | system | Fingerprint unchanged since authorization |
| archiving | archived | system | Upload verified against hashes |
| archived | publishing | system | Authorization still valid and fingerprint unchanged |
| publishing | published | system | Zenodo published and PHYCUS PR created |
| draft, needs_fixes, ready_for_review, authorized, archiving, archived | withdrawn | researcher | Not allowed once `publishing` starts |

Any edit to metadata or data after `ready_for_review` returns the submission to `draft` and voids
the authorization.

## Rules

- **Human authorization.** Only a human session can record license and publication authorization.
  Agent tokens are refused for this transition by the service layer, not just the UI.
- **License and consent** (SIP Open Science and Licensing Policy, adopted as project-lead direction, pending
  Board approval). The authorization event records: selected license, its SPDX identifier or link and
  text for custom licenses, the contributor's confirmation that they hold the authority to license
  the resource, their permission to index and publicly display descriptive metadata, the timestamp
  and the authorizing user. The original data owner chooses the license. A missing license blocks
  authorization. The allowed licenses and their acceptance levels are configuration, not code. NC and
  ND licenses are accepted but shown with their reuse implications. An agent may list the options
  and may not choose or change the license.
- **Fingerprint.** A hash over the HFX metadata, data hashes and chosen license. Authorization and
  curator approval reference it. Publishing refuses to proceed if it changed.
- **Resumable steps.** System steps are idempotent and store progress (for example Zenodo deposition
  ID). A restart resumes. HFX-tools' Zenodo state file semantics are reused.
- **Failures.** A failed system step keeps its state, records the error and attempt count, and is
  retried by the task queue or by a curator or administrator. No separate failed state.
- **Irreversible step.** Zenodo publication is the only irreversible action. It follows an explicit
  authorization and a verified draft.

## Audit log

Append-only table `AuditEvent`: id, submission, timestamp (UTC), actor type and ID, action,
from-state, to-state, fingerprint, details (JSON, no secrets), request ID. Rows are never updated
or deleted. All transitions go through one service function that writes the event in the same
database transaction as the state change.

## Recovery (issue #19)

`record_step_progress` stores step data once and refuses a different value, so a restarted step reuses
(for example) the Zenodo deposition ID. `record_failure` keeps the state and counts the attempt.
`retry_step` (curator or administrator) clears the error and keeps progress. A state change resets the
attempt count and error. Returning to `draft` clears progress. `stuck_submissions` lists failed or stale
system-state submissions. `resumable_submissions` lists an owner's unfinished submissions.

## Validation step (issue #29)

`submissions.validation.run_validation` runs while a submission is `validating`. It calls HFX-tools
through `integrations.hfx_tools` only (ADR 0009, pinned in `pyproject.toml`), stores the result with
`record_step_progress`, then moves to `ready_for_review` or `needs_fixes` as the system actor. An
adapter failure goes to `record_failure` and the submission stays `validating`. The wizard calls it
inline for now; the worker (ADR 0013) will call the same function.

## HFX metadata (issue #81)

The wizard collects the fields HFX 0.2.0 requires (cohort, resolution, method, nomenclature,
producer, data location) plus license, metadata license, `accessRights` and `attribution`.
`Submission.metadata` keeps `title`, `description` and the collected fragments under `hfx`.
`submissions.hfx_metadata.build_document` assembles the HFX document, taking `frequencyLocation`
from the data reference and `license` from `Submission.license`. `run_validation` passes that
document to the adapter. Not collected yet: `derivedFrom`, per-locus resolution, population
subdivisions, custom licenses. Individual-level data detection is still the adapter stub.
