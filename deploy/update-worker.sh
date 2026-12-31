#!/bin/sh
# Installs a newly built worker image (cron, every 10 minutes, on emeruth). Waits for a gap between jobs.
set -eu
cd "$(dirname "$0")"
image=ghcr.io/solcredio-admin/fphouse-worker:latest
timeout 1800 docker compose pull -q worker renderer
new() { [ "$(docker inspect -f '{{.Image}}' "$(docker compose ps -q "$1")" 2>/dev/null)" != "$(docker image inspect -f '{{.Id}}' "$2")" ]; }
# the renderer hands its job back and continues from the frames it already drew, so it never waits for a gap
if new renderer ghcr.io/solcredio-admin/fphouse-renderer:latest; then
  echo "$(date -Is) installing new renderer image"
  docker compose up -d --no-deps renderer
fi
new worker "$image" || exit 0
# wait up to 30 minutes for a gap between jobs, then install anyway: an interrupted job is queued again
for _ in $(seq 180); do
  [ "$(docker compose exec -T db psql -tA -U fphouse -d fphouse -c "select count(*) from jobs where status='running' and kind not in ('render','curated_storyboard')")" = 0 ] && break
  sleep 10
done
echo "$(date -Is) installing new worker image"
docker compose up -d --no-deps worker sandbox
./prune.sh
