#!/bin/sh
# Nightly-ish Postgres backup that survives restarts: checks hourly and dumps when the newest dump is older
# than 23 hours. Keeps 14 days locally; the archiver copies each dump to TrueNAS (kept 90 days there).
set -u
while true; do
  recent=$(find /backups -name 'fphouse-*.dump' -mmin -1380 | head -1)
  if [ -z "$recent" ]; then
    f="/backups/fphouse-$(date +%F-%H%M).dump"
    if pg_dump -Fc -f "$f.tmp" && mv "$f.tmp" "$f"; then
      echo "backup $f"
      find /backups -name 'fphouse-*.dump' -mtime +14 -exec rm -f {} \;
    else
      echo "backup FAILED"
      rm -f "$f.tmp"
    fi
  fi
  sleep 3600
done
