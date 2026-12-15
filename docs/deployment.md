# Deployment architecture

Status: proposed (issue #10). Container configuration in `compose.yaml` and `Dockerfile` (issue #47);
operations in `runbook.md` (issue #48). The development server `hfx-submit-dev` (Lightsail,
`us-east-1`, Ubuntu 24.04, 2 GB) was provisioned by the operator (issue #49). Deploys are run by
hand by the operator. Production OAuth registration still needs explicit SIP approval.

## Target

One small AWS Lightsail instance operated by SIP. Estimated monthly cost: a 2 GB Linux instance
plus snapshots, in the low tens of US dollars. To be confirmed against current pricing before
approval.

## Components on the instance

| Component | Choice |
|---|---|
| Reverse proxy and TLS | Caddy with automatic certificates |
| Application | Gunicorn serving Django in a container (`web` service) |
| Worker | Same image, runs the procrastinate worker (`worker` service, ADR 0013) |
| Database | PostgreSQL 16 in a container on the instance (`db` service, ADR 0016) |
| Static files | Served by WhiteNoise from the `web` container |
| Temporary uploads | Local ephemeral disk, size-capped, cleaned after processing |

## Operations

- **Backups:** nightly `pg_dump` to `/srv/hfx-submit/backups` on the server, plus weekly Lightsail
  snapshots. An S3 copy needs approval. A restore is tested before go-live.
- **Secrets:** `deploy/app.env`, readable by the service user only. Template: `deploy/app.env.example`. None in the repo.
- **Updates:** `deploy/deploy.sh <ref>` takes a dump, builds, migrates, restarts and checks health.
  `deploy/rollback.sh` returns to the previous image.
- **Monitoring:** `/healthz`, an external uptime check, and local log rotation. Details in `runbook.md`.
- **Access:** SSH by key only from a restricted IP range, instance firewall limited to 80 and 443.
  Only Caddy publishes ports. Django and PostgreSQL are reachable only inside Docker.
  Agents have no server access, no sudo and no Docker daemon access.
- **Scaling path:** move the database to a managed service, then add a second instance. Not needed for MVP.

## Out of scope

Large frequency datasets are not stored here. Zenodo holds them. The PHYCUS deployment is unchanged.
