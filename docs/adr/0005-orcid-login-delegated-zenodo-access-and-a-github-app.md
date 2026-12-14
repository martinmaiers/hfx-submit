# ADR 0005: ORCID login, delegated Zenodo access and a GitHub App

Status: Proposed

## Context

Researchers should not need GitHub knowledge, and the application must act on their behalf with minimal privilege.

## Decision

Authenticate with ORCID. Use the researcher's own Zenodo token (pasted in R3, OAuth in R4). Create PHYCUS pull requests through a SIP-owned GitHub App.

## Consequences

Researchers own their Zenodo records. The application stores sensitive tokens and needs encryption and rotation. The GitHub App is installed on `societyforimmunepolymorphism/phycus` only, with write access limited to branches and pull requests.
