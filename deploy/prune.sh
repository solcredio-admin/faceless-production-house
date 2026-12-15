#!/bin/sh
# Keeps emeruth's disk from filling with old images (runs after every deploy and daily from cron).
# Never touches volumes (the database lives there) or other stacks' images, except in emergency mode.
set -u
before=$(df --output=avail -BG / | tail -1 | tr -dc 0-9)
docker image prune -f >/dev/null
# superseded fphouse images: unused, not a rollback tag (pre-*)
docker images --format '{{.Repository}}:{{.Tag}} {{.ID}}' | grep -E '^(ghcr.io/solcredio-admin/)?fphouse-' | grep -v ':pre-' | while read -r name id; do
  docker image rm "$id" >/dev/null 2>&1 || true   # fails (kept) while a container uses it
done
docker builder prune -af >/dev/null
docker container prune -f --filter until=24h >/dev/null
# emergency: under 5 GB free, drop every unused image older than a week
[ "$before" -lt 5 ] && docker image prune -af --filter until=168h >/dev/null
echo "$(date -Is) prune: ${before} GB -> $(df --output=avail -BG / | tail -1 | tr -dc 0-9) GB free"
