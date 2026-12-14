# ADR 0001: Use Django, DRF, HTMX and PostgreSQL

Status: Proposed

## Context

The team needs a small, maintainable web application and API that SIP volunteers can operate cheaply.

## Decision

Use Django 5.2 LTS with Django REST Framework and HTMX for server-rendered pages, and PostgreSQL 16 for storage. No separate JavaScript front end.

## Consequences

One language and one deployable. The Django admin and auth ecosystem are available. HTMX limits rich client-side interactivity, which the wizard does not need. Alternatives considered: FastAPI with a SPA (more moving parts), Streamlit (not suited to accounts, API and audit).
