# ADR 0008: Encrypt stored credentials with rotatable keys and redact everywhere

Status: Proposed

## Context

HFX Submit stores researchers' Zenodo tokens (ADR 0005) and holds SIP platform secrets. A database
dump or log leak must not expose working credentials.

## Decision

Follow `docs/secrets-policy.md`. Encrypt stored tokens with authenticated encryption through one
helper, with key IDs and the owner bound to each row. Keep keys in the environment (or SSM), separate
from the database and backups. Store agent tokens as hashes. Redact secrets in logs, audit events and
API responses. Rotate and revoke as the policy lists. Do not persist GitHub installation tokens.

## Consequences

Backups and dumps do not expose tokens, and keys can rotate without downtime. The app needs a
re-encrypt command, a logging filter and tests that assert no token leaks. Losing all keys makes
stored tokens unrecoverable, so users must re-paste them. This is acceptable.
