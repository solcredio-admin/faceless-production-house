#!/bin/sh
# Installs a newly built worker image (cron, every 10 minutes, on emeruth). Waits for a gap between jobs.
set -eu
cd "$(dirname "$0")"
image=ghcr.io/solcredio-admin/fphouse-worker:latest
timeout 900 docker compose pull -q worker
[ "$(docker inspect -f '{{.Image}}' "$(docker compose ps -q worker)")" = "$(docker image inspect -f '{{.Id}}' "$image")" ] && exit 0
# wait up to 30 minutes for a gap between jobs, then install anyway: an interrupted job is queued again
for _ in $(seq 180); do
  [ "$(docker compose exec -T db psql -tA -U fphouse -d fphouse -c "select count(*) from jobs where status='running'")" = 0 ] && break
  sleep 10
done
echo "$(date -Is) installing new worker image"
docker compose up -d --no-deps worker sandbox
./prune.sh
