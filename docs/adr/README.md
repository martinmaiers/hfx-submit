# Architecture decision records

One file per decision, numbered. Status is Proposed until the PR merges, then Accepted. A later
ADR can supersede an earlier one.

| ADR | Title |
|---|---|
| 0001 | Use Django, DRF, HTMX and PostgreSQL |
| 0002 | API-first service layer |
| 0003 | Do not store large datasets or accept individual-level data |
| 0004 | Explicit state machine with human authorization gate |
| 0005 | ORCID login, delegated Zenodo access and a GitHub App |
| 0006 | Single Lightsail instance with PostgreSQL |
| 0007 | Depend on HFX-tools and keep R1 independent of HFX Submit |
| 0008 | Encrypt stored credentials with rotatable keys and redact everywhere |
| 0009 | Import HFX-tools as a library behind an adapter |
| 0010 | Prefer URL references and stream large uploads through the worker |
| 0011 | Detect individual-level data with layered checks and attestation |
| 0012 | Require curator approval and researcher authorization, in either order |
| 0013 | Use procrastinate for the PostgreSQL task queue |
| 0014 | SIP appoints curators and administrators, roles are assigned in the app |
| 0015 | Create PHYCUS pull requests with a GitHub App with contents and pull request write |
| 0016 | Start with PostgreSQL on the instance and nightly dumps |
