# Open architectural questions

Status: for team review (issue #13). Each question has a proposed answer. Decide in the issue or in
a PR that adds an ADR.

| # | Question | Proposal | Needed by |
|---|---|---|---|
| Q1 | Import HFX-tools as a library, or run it as a subprocess? | Library, behind an adapter, pinned to a released version. Long jobs run in the worker. A subprocess is the fallback if dependency conflicts appear **Accepted 2026-12-14, ADR 0009 (issue #62).** | M1 |
| Q2 | Do large files pass through HFX Submit to Zenodo, or does the researcher upload to Zenodo directly? | Prefer URL references. Where an upload is needed, stream through the worker with a size cap and a user-visible warning, never store **Accepted 2026-12-14, ADR 0010 (issue #67).** | M2 |
| Q3 | Which PostgreSQL-backed task queue? | Evaluate Django's built-in tasks and procrastinate. Choose in an ADR during M1 **Accepted 2026-12-14, ADR 0013 recommends procrastinate (issue #63).** | M1 |
| Q4 | How is individual-level genetic data detected? | Schema-level checks through HFX-tools, plus column-name and cardinality heuristics, plus a required submitter attestation. Curator review is the backstop **Accepted 2026-12-14, ADR 0011 (issue #64).** | M1 |
| Q5 | Who owns the license decision, and which licenses are allowed? | **Resolved by policy, pending Board approval.** The original data owner chooses the license. The allowed list and acceptance levels come from the SIP Open Science and Licensing Policy (`.github` repo, `policies/LICENSING.md`, section 5.1). It is adopted as project-lead direction and still needs SIP Board approval, so the list stays configuration. Implementation: hfx-submit#30 | R3 |
| Q6 | Does curator approval come before or after the researcher authorizes? | Both required before archiving, in either order (current state machine). Confirm the SIP governance process **Accepted 2026-12-14, ADR 0012 (issue #65). Confirmation with SIP governance is still open.** | M1 |
| Q7 | Is there a SIP Zenodo community, and who owns it? | **Resolved.** SIP runs https://zenodo.org/communities/sip. Submissions request inclusion and curators accept it, using the HFX-tools community functions | R3 |
| Q8 | Which GitHub App permissions does PHYCUS PR creation need? | Install the app on `societyforimmunepolymorphism/phycus` with contents and pull requests write. Push a branch there and open the PR against its default branch. Confirm branch protection allows it **Accepted 2026-12-14, ADR 0015 (issue #66). Branch protection still to confirm.** | R4 |
| Q9 | What does PHYCUS require of an incoming submission PR? | Agree a contract: file names, sidecar metadata, schema version, checks. Tracked in phycus issue #6 | R4 |
| Q10 | The `Count` column in NMDP files has no home in HFX 0.1.1. Drop, keep in source file, or extend the schema? | Out of scope for HFX Submit. Raise with hfx and decide in the R1 work | R1 |
| Q11 | Who is the administrator and curator population, and how are curators appointed? | SIP appoints. Roles are assigned by an administrator in the app **Accepted 2026-12-14, ADR 0014 (issue #68).** | R3 |
| Q12 | Is a managed PostgreSQL database worth the cost? | Start with PostgreSQL on the instance with nightly dumps. Revisit after the MVP **Accepted 2026-12-14, ADR 0016 (issue #69).** | R3 |
