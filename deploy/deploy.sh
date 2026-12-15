#!/usr/bin/env bash
# Deploy a release to the server (docs/runbook.md). Run by the operator (Martin) on the server.
#
# Usage: deploy/deploy.sh <git-ref>        e.g. deploy/deploy.sh v0.1.0  or a commit SHA
#
# Steps:
#   1. check the checkout is clean and the ref exists
#   2. record the running version in .deploy/previous (rollback.sh uses it)
#   3. take a pre-deploy database dump
#   4. check out the ref and build an image tagged with its commit
#   5. run migrations (the migrate service must succeed before web and worker start)
#   6. start the stack and wait for /healthz
# On failure it stops and prints the rollback command. It never rolls back on its own,
# because a migration may already have changed the schema.
set -euo pipefail

ref="${1:?usage: deploy.sh <git-ref>}"
app_dir="${APP_DIR:-/srv/hfx-submit}"
cd "$app_dir"

for cmd in git docker curl sha256sum; do
  command -v "$cmd" >/dev/null || { echo "missing on the server: $cmd" >&2; exit 1; }
done
docker compose version >/dev/null 2>&1 || { echo "missing: docker compose plugin" >&2; exit 1; }
[ -f deploy/app.env ] || { echo "deploy/app.env is missing (see app.env.example)" >&2; exit 1; }
[ -f .env ] || { echo ".env is missing (SITE_ADDRESS)" >&2; exit 1; }
if [ -n "$(git status --porcelain --untracked-files=no)" ]; then
  echo "tracked files changed on the server; refusing to deploy" >&2
  git status --short >&2
  exit 1
fi

git fetch --tags --quiet origin
target="$(git rev-parse --verify --quiet "$ref^{commit}" || git rev-parse --verify "origin/$ref^{commit}")"
version="$(git rev-parse --short=12 "$target")"

mkdir -p .deploy
current="$(git rev-parse --short=12 HEAD)"
if docker image inspect "hfx-submit:$current" >/dev/null 2>&1; then
  echo "$current" >.deploy/previous
fi

if docker compose ps --status running -q db | grep -q .; then
  BACKUP_LABEL="predeploy-$version" deploy/backup.sh
else
  echo "db is not running; no pre-deploy dump (first deploy)"
fi

git checkout --quiet --detach "$target"
export HFX_VERSION="$version"
docker compose build --pull web
docker tag "hfx-submit:$version" hfx-submit:local

if ! docker compose run --rm migrate; then
  echo "migration failed. Nothing restarted. The old version is still running." >&2
  echo "Fix forward, or check out the previous ref: git checkout $current" >&2
  exit 1
fi

docker compose up -d --remove-orphans
if ! deploy/healthcheck.sh; then
  echo "deploy of $version is unhealthy. To roll back: deploy/rollback.sh" >&2
  exit 1
fi

echo "$version" >.deploy/current
printf '%s %s %s\n' "$(date -u +%FT%TZ)" "$version" "$ref" >>.deploy/history
echo "deployed $version ($ref)"
