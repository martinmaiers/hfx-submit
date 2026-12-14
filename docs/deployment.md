# Deployment architecture (design only)

Status: proposed (issue #10). Container configuration in `compose.yaml` and `Dockerfile` (issue #47);
operations in `runbook.md` (issue #48). **Nothing is provisioned.** Provisioning and production OAuth
registration need explicit SIP approval (issue #49).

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

- **Backups:** nightly `pg_dump` to an S3 bucket with lifecycle expiry, plus weekly Lightsail snapshots.
  A restore is tested before go-live.
- **Secrets:** `deploy/app.env`, readable by the service user only. Template: `deploy/app.env.example`. None in the repo.
- **Updates:** deploy by pulling a tagged release. Database migrations run before the switch.
- **Monitoring:** `/healthz`, an external uptime check, and local log rotation. Details in `runbook.md`.
- **Access:** SSH by key only from a restricted IP range, instance firewall limited to 80 and 443.
- **Scaling path:** move the database to a managed service, then add a second instance. Not needed for MVP.

## Out of scope

Large frequency datasets are not stored here. Zenodo holds them. The PHYCUS deployment is unchanged.
