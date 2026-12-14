# ADR 0002: API-first service layer

Status: Proposed

## Context

Browser, CLI and MCP clients must all behave the same, and agents are first-class users.

## Decision

Put business rules in service modules. The REST API at /api/v1 and the HTMX views both call them. CLI and MCP use the REST API.

## Consequences

Rules are tested once. Views stay thin. Some HTMX conveniences need small service additions. External API stability is promised only from R5.
