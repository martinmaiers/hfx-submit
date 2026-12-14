# ADR 0014: SIP appoints curators and administrators, roles are assigned in the app

Status: Proposed

Decides open question Q11 (issue #68). Accepted by Martin Maiers on 2026-12-14.

## Context

Curators decide on submissions and administrators manage the platform. The app needs a rule for who
holds these roles and how they get them.

## Decision

SIP decides who is a curator or administrator. An administrator assigns the role to an account in the
app. Roles are not self-service. Role changes are recorded as audit events.

## Consequences

The app needs an administrator role, a role-assignment screen or command and audit events for
changes. The first administrator needs a bootstrap command. SIP's own process for choosing people is
outside the app.
