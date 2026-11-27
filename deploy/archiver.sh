#!/bin/sh
# Copies finished files from emeruth to the TrueNAS share, verifying sha256 before anything counts as archived.
# Runs in its own container, so a NAS outage only stops this loop: the worker, db and local backups keep running.
# Reports a heartbeat to the workers table (shows as 'archiver' on the dashboard; 'down' after 90 s without one).
set -u
LOCAL=/local NAS=/nas
beat() { psql -qtAc "INSERT INTO workers (name, kind, host, state, heartbeat_at) VALUES ('emeruth-archiver-0','archive','emeruth','$1',now())
  ON CONFLICT (name) DO UPDATE SET state=EXCLUDED.state, heartbeat_at=now()" >/dev/null 2>&1 || true; }

copy_verified() {  # $1 = source file, $2 = destination dir
  dst="$2/$(basename "$1")"
  [ -f "$dst" ] && return 0
  cp "$1" "$dst.part" && [ "$(sha256sum < "$1")" = "$(sha256sum < "$dst.part")" ] && mv "$dst.part" "$dst" && echo "archived $dst" \
    || { rm -f "$dst.part"; echo "ERROR archiving $1"; return 1; }
}

while true; do
  if mkdir -p $NAS/research $NAS/projects $NAS/published $NAS/analytics $NAS/logs $NAS/backups 2>/dev/null; then
    beat working
    ok=1
    for f in $LOCAL/backups/fphouse-*.dump; do [ -f "$f" ] && { copy_verified "$f" $NAS/backups || ok=0; }; done
    find $NAS/backups -name 'fphouse-*.dump' -mtime +90 -delete
    date -u +%FT%TZ > $NAS/logs/archiver-last-run
    [ $ok = 1 ] && state=idle || state=down
  else
    echo "NAS not writable; will retry"
    state=down
  fi
  # Sleep in short steps so the heartbeat stays fresh between hourly runs.
  beat $state
  for _ in $(seq 1 60); do sleep 60; beat $state; done
done
