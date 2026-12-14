# Deployment architecture (design only)

Status: proposed (issue #10). **Nothing is provisioned.** Provisioning and production OAuth
registration need explicit SIP approval (issue #49).

## Target

One small AWS Lightsail instance operated by SIP. Estimated monthly cost: a 2 GB Linux instance
plus snapshots, in the low tens of US dollars. To be confirmed against current pricing before
approval.

## Components on the instance

| Component | Choice |
|---|---|
| Reverse proxy and TLS | Caddy with automatic certificates |
| Application | Gunicorn serving Django, run as a container or systemd service |
| Worker | Same image, runs the task queue |
| Database | PostgreSQL 16 on the instance, or a Lightsail managed database if budget allows |
| Static files | Served by Caddy or WhiteNoise |
| Temporary uploads | Local ephemeral disk, size-capped, cleaned after processing |

## Operations

- **Backups:** nightly `pg_dump` to an S3 bucket with lifecycle expiry, plus weekly Lightsail snapshots.
  A restore is tested before go-live.
- **Secrets:** environment file readable by the service user only, or AWS SSM Parameter Store. None in the repo.
- **Updates:** deploy by pulling a tagged release. Database migrations run before the switch.
- **Monitoring:** `/healthz`, an external uptime check, and log shipping to CloudWatch or local rotation.
- **Access:** SSH by key only from a restricted IP range, instance firewall limited to 80 and 443.
- **Scaling path:** move the database to a managed service, then add a second instance. Not needed for MVP.

## Out of scope

Large frequency datasets are not stored here. Zenodo holds them. The PHYCUS deployment is unchanged.
