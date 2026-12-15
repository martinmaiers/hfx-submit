#!/usr/bin/env bash
# Wait until web reports healthy and the public URL answers /healthz. Used by deploy, rollback
# and restore. Exits non-zero after about 2 minutes.
set -euo pipefail

app_dir="${APP_DIR:-/srv/hfx-submit}"
cd "$app_dir"
# shellcheck disable=SC1091
[ -f .env ] && . ./.env

for _ in $(seq 1 24); do
  state="$(docker inspect --format '{{.State.Health.Status}}' "$(docker compose ps -q web)" 2>/dev/null || true)"
  if [ "$state" = "healthy" ]; then
    if [ -z "${SITE_ADDRESS:-}" ] || curl -fsS --max-time 5 -o /dev/null "https://$SITE_ADDRESS/healthz"; then
      echo "healthy"
      exit 0
    fi
  fi
  sleep 5
done
echo "not healthy after 2 minutes (web: ${state:-unknown})" >&2
docker compose ps >&2
docker compose logs --tail 50 web >&2
exit 1
