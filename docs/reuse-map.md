# Reuse map: HFX, HFX-tools and PHYCUS

Inspected 2026-12-14 against `hfx` main (schema 0.1.1), `hfx-tools` (main plus the open PRs #11
and #12) and `phycus` main. This document records what HFX Submit reuses and what it must not
reimplement. Rule: scientific processing lives in HFX-tools. HFX Submit orchestrates.

## Existing functionality

| Area | Where it lives | HFX Submit action |
|---|---|---|
| HFX JSON Schema 0.1.0 and 0.1.1 | `hfx` repo, bundled in `hfx_tools/schemas` | Consume through HFX-tools. Never copy the schema. |
| Build, pack, inspect, QC of HFX bundles | `hfx_tools` (`build`, `pack`, `inspect`, `qc`) | Call. |
| Full-schema validation, remote and gzip CSV loading | `hfx_tools` (`schema`, `remote`, `io`, merged PR #9) | Call. |
| Locus reduction | `hfx_tools.reduce` | Call if a workflow needs it. |
| Release inventory and QC for large files | `hfx_tools.release_qc` (merged PR #10) | Call. Streams large files, so HFX Submit never needs to hold them. |
| Release preparation and documentation | PR #12 `hfx-prepare-release` (open) | Depends on merge. |
| Zenodo drafts, upload, verify, publish, community requests, versions, resumable state | `hfx_tools.zenodo` and `hfx-zenodo` CLI, PR #11 (open) | Wrap. Add approval gates in HFX Submit, not new Zenodo logic. |
| ORCID checksum validation, submission identity | `hfx_tools.submission_identity` | Reuse the validator. |
| GitHub OAuth login and an HFX inspector in Streamlit | `hfx_tools.streamlit_app` | Superseded by the HFX Submit wizard. Not reused. |
| Catalog site generation | `phycus` (`metadata_parser`, `site_generator`) | Not touched. |
| Submission intake | PHYCUS pull requests adding files under `submission/` | HFX Submit creates this PR through a GitHub App. |

## Gaps that belong in HFX-tools, not here

- A stable, documented Python API for validation, QC and Zenodo (tracked in hfx-tools#18).
- Standard release configuration and submission manifest formats (hfx-tools#19).
- Anything that parses frequency data, computes QC statistics or talks to the Zenodo API.

## Known PHYCUS constraints that affect the design

- PHYCUS accepts submissions only as files in a pull request. HFX Submit must create a branch and PR
  on behalf of contributors who do not use GitHub.
- The PHYCUS parser predates schema 0.1.1 (for example `subdivision`). Intake checks need to be
  agreed first (phycus issue tracked in Project 1).
- The PHYCUS site CI commits generated files to `main`. HFX Submit must not depend on that behavior.

## Dependency risk

HFX-tools is not yet a stable library. The Zenodo and prepare-release work is in open PRs. HFX Submit
pins a released HFX-tools version and starts integration after those PRs merge. The R1 NMDP
publication does not wait for HFX Submit.
