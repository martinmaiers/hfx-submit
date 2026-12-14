# ADR 0006: Single Lightsail instance with PostgreSQL

Status: Proposed

## Context

SIP needs inexpensive, maintainable infrastructure, and the load is small.

## Decision

Run the app, worker and database on one Lightsail instance behind Caddy, with nightly dumps to S3 and weekly snapshots. Use a PostgreSQL-backed task queue, no Redis.

## Consequences

Low cost and few components. A single instance is a single point of failure, accepted for the MVP. Nothing is provisioned until SIP approves.
