#!/usr/bin/env bash
# Restore drill (ADR 0016, docs/runbook.md). Restores a dump into a THROWAWAY PostgreSQL container
# and runs sanity queries. Never touches the production database or volume.
# Usage: deploy/restore-test.sh <dump-file>      (download it first with `aws s3 cp`)
set -euo pipefail

dump="${1:?usage: restore-test.sh <dump-file>}"
[ -f "$dump" ] || { echo "no such file: $dump" >&2; exit 1; }

name="hfx-restore-test-$$"
trap 'docker rm -f "$name" >/dev/null 2>&1 || true' EXIT

docker run -d --name "$name" -e POSTGRES_PASSWORD=throwaway -e POSTGRES_DB=restore postgres:16 >/dev/null
for _ in $(seq 1 30); do
  docker exec "$name" pg_isready -U postgres -d restore >/dev/null 2>&1 && break
  sleep 1
done

docker exec -i "$name" pg_restore -U postgres -d restore --no-owner --exit-on-error <"$dump"

# Sanity: tables exist and key tables are readable. Compare counts with production by eye.
docker exec "$name" psql -U postgres -d restore -At -c \
  "select 'tables', count(*) from information_schema.tables where table_schema='public'"
docker exec "$name" psql -U postgres -d restore -At -c \
  "select 'migrations', count(*), max(applied) from django_migrations"
docker exec "$name" psql -U postgres -d restore -At -c \
  "select 'users', count(*) from auth_user" || true
echo "restore test ok: $dump"
