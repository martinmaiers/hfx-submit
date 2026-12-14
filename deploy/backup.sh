#!/usr/bin/env bash
# Nightly PostgreSQL dump to S3 (ADR 0016, docs/runbook.md). Run from cron or a systemd timer on
# the instance as the service user. Not run by CI. Needs the aws CLI with credentials limited to
# s3:PutObject on the backup bucket.
#
# Required environment (set in /etc/hfx-submit/backup.env, not in git):
#   BACKUP_BUCKET     S3 bucket name, with default encryption and a lifecycle rule (runbook).
# Optional:
#   BACKUP_PREFIX     key prefix, default "pg"
#   HEALTHCHECK_URL   dead-man's-switch URL pinged only after a successful upload
#   COMPOSE_DIR       directory holding compose.yaml, default /opt/hfx-submit
set -euo pipefail

: "${BACKUP_BUCKET:?BACKUP_BUCKET is required}"
prefix="${BACKUP_PREFIX:-pg}"
cd "${COMPOSE_DIR:-/opt/hfx-submit}"

stamp="$(date -u +%Y%m%dT%H%M%SZ)"
tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT
dump="$tmp/hfxsubmit-$stamp.dump"

# Custom format, compressed. Credentials stay inside the db container's environment.
docker compose exec -T db sh -c 'pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" -Fc' >"$dump"

# An empty or truncated dump must fail loudly rather than overwrite good history.
[ "$(wc -c <"$dump")" -gt 1024 ] || { echo "dump suspiciously small" >&2; exit 1; }
docker compose exec -T db pg_restore --list <"$dump" >/dev/null

aws s3 cp "$dump" "s3://$BACKUP_BUCKET/$prefix/$(basename "$dump")" --only-show-errors

[ -z "${HEALTHCHECK_URL:-}" ] || curl -fsS --retry 3 -o /dev/null "$HEALTHCHECK_URL"
echo "backup ok: $(basename "$dump")"
