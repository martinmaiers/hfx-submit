#!/usr/bin/env bash
# PostgreSQL dump for hfx-submit (ADR 0016, docs/runbook.md). Run by the operator, by cron, and
# by deploy.sh before every deploy. Not run by CI or by agents.
#
# Writes a checked, compressed dump to $BACKUP_DIR on the server and prunes old ones.
# No AWS resources are needed. An off-server copy (S3) is optional and needs a bucket that SIP
# has approved: set BACKUP_BUCKET only after that bucket exists.
#
# Optional environment (for cron: /etc/hfx-submit/backup.env, mode 600, not in git):
#   APP_DIR          compose directory, default /srv/hfx-submit
#   BACKUP_DIR       default $APP_DIR/backups
#   KEEP_DAYS        days of dumps to keep on the server, default 14
#   BACKUP_LABEL     word added to the file name, e.g. "predeploy"
#   BACKUP_BUCKET    S3 bucket for an off-server copy (needs approval; unset = skip)
#   HEALTHCHECK_URL  dead-man's-switch URL pinged only after a successful backup
set -euo pipefail

app_dir="${APP_DIR:-/srv/hfx-submit}"
backup_dir="${BACKUP_DIR:-$app_dir/backups}"
keep_days="${KEEP_DAYS:-14}"
label="${BACKUP_LABEL:-nightly}"
cd "$app_dir"

umask 077
mkdir -p "$backup_dir"
stamp="$(date -u +%Y%m%dT%H%M%SZ)"
dump="$backup_dir/hfxsubmit-$stamp-$label.dump"
partial="$dump.partial"
trap 'rm -f "$partial"' EXIT

# Custom format, compressed. Credentials stay inside the db container's environment.
docker compose exec -T db sh -c 'pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" -Fc' >"$partial"

# An empty or truncated dump must fail loudly rather than replace good history.
[ "$(wc -c <"$partial")" -gt 1024 ] || { echo "dump suspiciously small" >&2; exit 1; }
docker compose exec -T db pg_restore --list <"$partial" >/dev/null
mv "$partial" "$dump"
sha256sum "$dump" >"$dump.sha256"

# Prune old dumps. Pre-deploy dumps follow the same rule.
find "$backup_dir" -name 'hfxsubmit-*.dump*' -type f -mtime +"$keep_days" -delete

if [ -n "${BACKUP_BUCKET:-}" ]; then
  aws s3 cp "$dump" "s3://$BACKUP_BUCKET/pg/$(basename "$dump")" --only-show-errors
fi

[ -z "${HEALTHCHECK_URL:-}" ] || curl -fsS --retry 3 -o /dev/null "$HEALTHCHECK_URL"
echo "$dump"
