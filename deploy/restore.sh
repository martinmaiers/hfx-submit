#!/usr/bin/env bash
# Restore a dump into the PRODUCTION database (docs/runbook.md). Destructive: it replaces all
# current data. Run by the operator only. To test a dump safely, use deploy/restore-test.sh.
#
# Usage: deploy/restore.sh <dump-file> --yes-replace-production-data
#
# Steps: check the dump, stop web and worker, take a safety dump of the current state, recreate
# the database, restore, start the stack, check /healthz.
set -euo pipefail

dump="${1:?usage: restore.sh <dump-file> --yes-replace-production-data}"
confirm="${2:-}"
app_dir="${APP_DIR:-/srv/hfx-submit}"
cd "$app_dir"

[ -f "$dump" ] || { echo "no such file: $dump" >&2; exit 1; }
if [ "$confirm" != "--yes-replace-production-data" ]; then
  echo "refusing: this replaces all production data. Re-run with --yes-replace-production-data" >&2
  exit 2
fi
if [ -f "$dump.sha256" ]; then
  (cd "$(dirname "$dump")" && sha256sum -c "$(basename "$dump").sha256")
fi
docker compose exec -T db pg_restore --list <"$dump" >/dev/null

docker compose stop web worker caddy
BACKUP_LABEL=prerestore "$app_dir/deploy/backup.sh"

docker compose exec -T db sh -c \
  'dropdb -U "$POSTGRES_USER" --if-exists "$POSTGRES_DB" && createdb -U "$POSTGRES_USER" "$POSTGRES_DB"'
docker compose exec -T db sh -c \
  'pg_restore -U "$POSTGRES_USER" -d "$POSTGRES_DB" --no-owner --exit-on-error' <"$dump"

docker compose up -d
"$app_dir/deploy/healthcheck.sh"
echo "restore ok: $dump"
