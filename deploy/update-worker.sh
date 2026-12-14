#!/bin/sh
# Installs a newly built worker image (cron, every 10 minutes, on emeruth). Waits while a job is running.
set -eu
cd "$(dirname "$0")"
image=ghcr.io/solcredio-admin/fphouse-worker:latest
timeout 900 docker compose pull -q worker
[ "$(docker inspect -f '{{.Image}}' "$(docker compose ps -q worker)")" = "$(docker image inspect -f '{{.Id}}' "$image")" ] && exit 0
busy=$(docker compose exec -T db psql -tA -U fphouse -d fphouse -c "select count(*) from jobs where status='running'")
[ "$busy" = 0 ] || exit 0
echo "$(date -Is) installing new worker image"
docker compose up -d --no-deps worker sandbox
