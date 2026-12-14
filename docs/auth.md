# Account onboarding and delegated authentication

Status: proposed (issue #8). No production OAuth application is registered yet.

## Goals

- Researchers sign in without GitHub knowledge.
- The application acts on external systems only with delegated, revocable, least-privilege access.
- Credentials are encrypted and never logged.

## Identity: ORCID

Sign in with ORCID using OpenID Connect (authorization code flow). The ORCID iD is the stable
account key. Names and email come from the ORCID record when public, otherwise the user enters them.
HFX-tools already validates ORCID checksums and is reused for any manually entered iD.
Sandbox ORCID is used in development and CI. Production registration needs SIP approval.

## Zenodo

| Phase | Mechanism |
|---|---|
| R3 | The user pastes a personal Zenodo access token with `deposit:write` and `deposit:actions`. Stored encrypted, scoped to the submission workflow, deletable by the user at any time |
| R4 | Zenodo OAuth2 authorization code flow where supported, replacing token paste. Tokens refreshed or re-requested as needed |

Deposits are created under the researcher's own Zenodo account so the researcher owns the record.
SIP curation of a Zenodo community is an open question (see `open-questions.md`).

## GitHub

Contributors never need a GitHub account. A **GitHub App** owned by SIP creates the branch and pull
request for PHYCUS on their behalf. Installation tokens are short-lived and minted per use. App
permissions: contents and pull requests write on the PHYCUS submission repository only. The PR
credits the researcher by ORCID and name in its body. The App is installed on `societyforimmunepolymorphism/phycus`, where it opens the PRs.

## Roles

Roles (researcher, curator, administrator) are stored on the account and assigned by an
administrator. Agent access is a separate token type tied to a researcher account (R5).

## Credential storage

- Encryption with a key from the environment (rotation supported by key IDs). Key never in the repo.
- Never returned by the API and never written to logs or audit details.
- Disconnecting an integration deletes the credential.
- Tokens are used server-side only, inside the integration adapters.

## Threats considered

Token theft from the database (encryption at rest), CSRF (Django middleware), open redirect in the
OAuth callback (state and fixed redirect URIs), account takeover through ORCID email (the ORCID iD
is the key, not email), confused deputy between researchers (every integration call is scoped to the
submission owner's credential).

## Role mapping (issue #18)

`accounts.Profile.role` (`researcher` default, `curator`, `administrator`) is set only by an administrator
(`accounts.services.set_role`; the last administrator cannot be demoted). `actor_for_user` turns an account
into a `submissions.states.Actor`; `human_session` must be true only for a browser session.
`actor_for_agent` builds an agent actor for one researcher account and is never a human session.
Read-side checks live in `submissions/permissions.py`.
