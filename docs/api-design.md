# API-first design

Status: proposed (issue #9). Skeleton in M1, stable external API in R5.

## Layering

Browser (HTMX), CLI and MCP all use the same services. The REST API is the contract the CLI and MCP
use. The HTMX views call services directly but are held to the same rules and tests.

## Conventions

- Base path `/api/v1/`. A breaking change creates `/api/v2/`.
- JSON. Resources: `submissions`, `submissions/{id}/files`, `submissions/{id}/validation`,
  `submissions/{id}/events`, `submissions/{id}/authorization`, `me`, `integrations`.
- State changes are explicit action endpoints (`POST /submissions/{id}/submit`), not field edits.
  They call the same transition service as the UI.
- Authentication: session for the browser. Scoped tokens for agents and CLI in R5.
- Authorization endpoint (`.../authorization`) accepts only human sessions.
- Idempotency: `Idempotency-Key` header on mutating calls. Action endpoints are safe to repeat.
- Resumability: clients read state and `next_actions` from the submission and continue.
- Errors: `{ "error": { "code", "message", "details" } }` with stable codes.
- Pagination: cursor-based. Filtering by state and owner.
- OpenAPI: generated from DRF (drf-spectacular) and checked in CI for drift from R3, published in R5.
- Rate limits and request size limits on every endpoint. File upload size is capped.

## Large data

The API accepts URL references to frequency data. Direct upload is size-limited, validated by
streaming and deleted afterward. The API never returns frequency data it has not been asked to
validate.

## Clients

| Client | Release | Notes |
|---|---|---|
| Browser | R3 | HTMX, session auth |
| CLI | R5 | Thin Python client over the API |
| MCP server | R5 | Tools map to API operations. The authorize step is never exposed as a tool that can complete |
