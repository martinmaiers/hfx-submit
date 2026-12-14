# Architecture

Status: proposed for team review (issue #6). Decisions are recorded as ADRs under `docs/adr/`.

## Principles

1. **Orchestrate, do not reimplement.** Validation, QC and Zenodo logic stay in HFX-tools.
2. **API first.** The browser UI, CLI and later MCP server call the same service layer.
3. **Do not hold the data.** Frequency datasets are streamed through validation or referenced by
   URL. The application stores metadata, hashes, QC summaries and the audit trail.
4. **No individual-level genetic data.** Only population-level frequencies are in scope.
5. **Humans authorize.** License selection and publication need an explicit, recorded human action.
   Agents can prepare and request. They cannot approve.
6. **Resumable and auditable.** Every step is idempotent and every transition is logged.
7. **Cheap and maintainable.** One small Lightsail instance, PostgreSQL, no Redis, no Kubernetes.

## Context

```
 researcher / agent / curator
        |  browser (HTMX)   CLI   MCP
        v
   +---------------------------+
   |        HFX Submit         |---> HFX-tools (validate, QC, Zenodo publish)
   |  Django + DRF + HTMX      |---> Zenodo (via HFX-tools, user's delegated auth)
   |  PostgreSQL               |---> GitHub App (PR to PHYCUS)
   +---------------------------+---> ORCID (login)
```

## Stack

Django 5.2 LTS, Django REST Framework, HTMX with django-htmx, PostgreSQL 16, uv, ruff, pytest.
Server-rendered pages with HTMX fragments. No separate JavaScript build.

## Modules (Django apps)

| App | Responsibility |
|---|---|
| `accounts` | Users, ORCID identity, linked Zenodo and GitHub credentials, roles |
| `submissions` | Submission model, state machine, audit log, manifests |
| `integrations` | Adapters: HFX-tools, Zenodo, GitHub App, ORCID. Each hides one external system behind an interface so tests use fakes |
| `curation` | Curator review queue and decisions |
| `api` | DRF serializers and viewsets. Thin, delegates to services |
| `web` | HTMX views and templates. Thin, delegates to services |
| `core` | Health check, shared utilities |

Rule: business logic lives in `services` modules inside each app. Views and API viewsets only
translate requests to service calls and results to responses.

## Data handling

- Uploads are limited in size, written to temporary storage, validated by HFX-tools, then deleted.
- The preferred path is a URL reference (`frequencyLocation`) to data already hosted, for example on
  Zenodo. HFX-tools can validate remote files by streaming.
- Stored per submission: HFX metadata, file names, sizes, SHA-256 and MD5 hashes, QC summary,
  Zenodo deposition and DOI, PHYCUS PR reference, audit events.
- A guard rejects inputs that look individual-level (for example sample identifiers or genotype
  columns) before any processing. See open question Q4.

## Background work

Validation of large files and external calls run outside the request. Proposal: a PostgreSQL-backed
task queue so no extra service is required. Each task is idempotent and records progress in the
submission so a restart resumes from the last completed step. See open question Q3.

## Submission lifecycle (summary)

`draft -> validating -> needs_fixes -> ready_for_review -> authorized -> archiving -> archived ->
publishing -> published`, with `rejected` and `withdrawn` terminal states. The full state machine,
guards and actor permissions are defined in issue #7 and its document.

## API-first layering

```
HTMX views ----\
DRF API -------+--> services --> models / integrations
CLI, MCP ------/   (via the API)
```

The API is versioned under `/api/v1/`. Session authentication serves the browser. Token
authentication for agents is added for R5. Authorization is checked in services, so every client
gets the same rules.

## Security boundaries

- OAuth tokens and Zenodo tokens are encrypted at rest and never logged.
- Least-privilege GitHub App, limited to creating branches and PRs on the PHYCUS repositories.
- CSRF protection on all browser forms, secure cookies outside development.
- Secrets come from environment variables, never from the repository.

## Environments

Local development with SQLite or PostgreSQL. CI on PostgreSQL 16. One production instance on AWS
Lightsail operated by SIP. Deployment design is issue #10. Nothing is provisioned yet.

## Open questions

Tracked in the open-questions document (issue #13). Those that affect this design:

- Q1 Does HFX-tools get imported as a library or run as a subprocess?
- Q2 Do large files pass through HFX Submit to Zenodo, or does the user upload to Zenodo directly?
- Q3 Which PostgreSQL-backed task queue?
- Q4 How are individual-level data detected?
