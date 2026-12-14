# Operations runbook: backup, restore and monitoring

Status: proposed (issue #48). Applies once the instance exists (issue #49). **Nothing here is
provisioned yet.** Commands that create AWS resources are run by a SIP operator, not by CI or an
agent. Builds on `deployment.md`, `secrets-policy.md`, ADR 0006, ADR 0008 and ADR 0016.

## Layout on the instance

| Path | Content |
|---|---|
| `/opt/hfx-submit` | Checkout of a tagged release: `compose.yaml`, `deploy/` |
| `/opt/hfx-submit/deploy/app.env` | App and database secrets. Mode `600`, owner the service user |
| `/opt/hfx-submit/.env` | `SITE_ADDRESS` and `HFX_VERSION` for compose. No secrets |
| `/etc/hfx-submit/backup.env` | `BACKUP_BUCKET`, `HEALTHCHECK_URL`. Mode `600` |

Services (`compose.yaml`): `db` (PostgreSQL 16), `migrate` (one-shot `migrate`, including the
procrastinate job tables), `web` (Gunicorn, static files through WhiteNoise), `worker`
(procrastinate, ADR 0013) and `caddy` (TLS and reverse proxy).

## Deploy or update

```
cd /opt/hfx-submit
git fetch --tags && git checkout vX.Y.Z
docker compose build
docker compose up -d          # migrate runs and must succeed before web and worker start
docker compose ps
curl -fsS https://$SITE_ADDRESS/healthz
```

Rollback: check out the previous tag and run `docker compose up -d --build`. A migration that
cannot be reversed needs a restore from the dump taken before the deploy, so run
`deploy/backup.sh` by hand before deploying a release with migrations.

## Backups (ADR 0016)

- **What:** `deploy/backup.sh` runs `pg_dump -Fc` inside the `db` container, checks the dump with
  `pg_restore --list`, uploads it to `s3://$BACKUP_BUCKET/pg/` and pings `HEALTHCHECK_URL`.
- **When:** nightly at 02:30 UTC from the service user's crontab:
  `30 2 * * * set -a; . /etc/hfx-submit/backup.env; /opt/hfx-submit/deploy/backup.sh >>/var/log/hfx-backup.log 2>&1`
- **Where:** an S3 bucket in the same account, separate from the instance. Block public access,
  default encryption (SSE-S3), versioning on. Lifecycle: delete current objects after 35 days and
  noncurrent versions after 7 days.
- **Who can write:** an IAM user or role whose policy allows only `s3:PutObject` on
  `arn:aws:s3:::$BACKUP_BUCKET/pg/*`. It cannot list, read or delete, so a compromised instance
  cannot erase backup history. Restores use an operator's own credentials.
- **Keys apart (ADR 0008):** the dump holds encrypted token ciphertext only. The credential
  encryption keys and `DJANGO_SECRET_KEY` live in `app.env` and are never in the dump. Keep a copy
  of `app.env` in the SIP password manager. Without it a restored database cannot decrypt tokens,
  which is acceptable: researchers reconnect Zenodo.
- **Snapshots:** weekly Lightsail automatic snapshots of the instance as a second, coarser layer.
- **Recovery point:** up to 24 hours of data (ADR 0016). Recovery time target: 2 hours.

## Restore

Restore drill (run before go-live, then quarterly, and after any change to the backup script):

```
aws s3 cp s3://$BACKUP_BUCKET/pg/<latest>.dump /tmp/
deploy/restore-test.sh /tmp/<latest>.dump
```

The script restores into a throwaway `postgres:16` container, prints table, migration and user
counts, and removes the container. Record the date, dump name, counts and time taken in the
issue tracker. A drill that fails blocks go-live and is an incident.

Production restore (data loss or a bad migration):

```
cd /opt/hfx-submit
docker compose stop web worker
deploy/backup.sh                                   # keep the broken state, just in case
docker compose exec -T db sh -c 'dropdb -U "$POSTGRES_USER" "$POSTGRES_DB" && createdb -U "$POSTGRES_USER" "$POSTGRES_DB"'
docker compose exec -T db sh -c 'pg_restore -U "$POSTGRES_USER" -d "$POSTGRES_DB" --no-owner --exit-on-error' < /tmp/<dump>
docker compose up -d
curl -fsS https://$SITE_ADDRESS/healthz
```

Instance lost: create an instance from the latest Lightsail snapshot, or a fresh one following
issue #49, then restore the latest dump as above and point DNS at the new static IP.

## Monitoring and alerts

| Signal | Check | Alert to |
|---|---|---|
| Site up | External HTTPS check of `/healthz` every 5 minutes (Lightsail does not do this; use a free uptime service) | SIP operators' email |
| Backup ran | Dead-man's switch: `backup.sh` pings `HEALTHCHECK_URL` only on success; alert if no ping for 26 hours | SIP operators' email |
| Instance health | Lightsail metric alarms: CPU above 80% for 15 minutes, status check failed | SIP operators' email |
| Disk | Weekly `df -h` in the operator check; alarm when the root disk passes 80% | SIP operators' email |
| TLS | The uptime check fails on an expired certificate. Caddy renews automatically | SIP operators' email |
| Cost | AWS Budget (below) | SIP treasurer and operators |

Logs: containers log to stdout. Docker's `json-file` driver with rotation keeps them bounded; set
`"log-opts": {"max-size": "10m", "max-file": "5"}` in `/etc/docker/daemon.json`. Read with
`docker compose logs --since 1h web worker`. Logs never contain secrets (`secrets-policy.md`).

Weekly operator check (10 minutes): `docker compose ps`, `df -h`, the last backup log line, the
uptime history and `apt list --upgradable`.

## Cost budget

To be confirmed against current AWS pricing before SIP approval (issue #49).

| Item | Monthly estimate (USD) |
|---|---|
| Lightsail instance, 2 GB, includes static IP and transfer allowance | about 12 |
| Lightsail automatic snapshots (about 40 GB retained) | about 2 |
| S3 backups (35 nightly dumps, well under 5 GB) | under 1 |
| Uptime check and dead-man's switch on free tiers | 0 |
| **Total** | **about 15** |

An AWS Budget of 25 USD per month alerts the SIP treasurer and operators at 80% actual and 100%
forecast spend. Exceeding it is reviewed before the next month, not handled by shutting the site
down automatically.
