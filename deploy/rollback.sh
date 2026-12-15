#!/usr/bin/env bash
# Roll back to the previous deployed version (docs/runbook.md). Run by the operator.
#
# Usage: deploy/rollback.sh [<version>]     default: the version in .deploy/previous
#
# It re-uses the image already on the server, so no build is needed.
# Migrations are NOT reversed. If the failed release changed the schema, the old code may not
# work with it: restore the pre-deploy dump with deploy/restore.sh instead (its name contains
# "predeploy-<version>").
set -euo pipefail

app_dir="${APP_DIR:-/srv/hfx-submit}"
cd "$app_dir"

version="${1:-$(cat .deploy/previous 2>/dev/null || true)}"
[ -n "$version" ] || { echo "no previous version recorded in .deploy/previous" >&2; exit 1; }
docker image inspect "hfx-submit:$version" >/dev/null || {
  echo "image hfx-submit:$version is not on this server" >&2
  exit 1
}

git checkout --quiet --detach "$version"
export HFX_VERSION="$version"
docker tag "hfx-submit:$version" hfx-submit:local
docker compose up -d --no-build --remove-orphans web worker caddy
deploy/healthcheck.sh

echo "$version" >.deploy/current
printf '%s %s rollback\n' "$(date -u +%FT%TZ)" "$version" >>.deploy/history
echo "rolled back to $version"
echo "Pre-deploy dumps, if the schema must be restored too:"
find backups -maxdepth 1 -name '*predeploy*.dump' -printf '%T@ %p\n' 2>/dev/null \
  | sort -rn | head -3 | cut -d' ' -f2- || true
