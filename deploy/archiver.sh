#!/bin/sh
# Archiver: the only process that touches the TrueNAS share. A NAS outage stops only this loop.
#  - backups/        : verified copies of nightly DB dumps (kept 90 days)
#  - review/<pid>/   : finished projects waiting for human review (capped, see settings.storage)
#  - approved/<pid>/ : moved here on approval (uncapped until the NAS is nearly full)
#  - rejected/<pid>/ : moved here on rejection; the video is deleted after N days, the rest is kept for learning
#  - published/<pid>/: moved here after a verified upload; the video is deleted N days after publishing
# Usage is written to settings.nas_usage, which the feeder reads to pause new productions.
set -u
LOCAL=/local NAS=/nas
q() { psql -qtA -c "$1" 2>/dev/null; }
beat() { q "INSERT INTO workers (name, kind, host, state, heartbeat_at) VALUES ('emeruth-archiver-0','archive','emeruth','$1',now())
  ON CONFLICT (name) DO UPDATE SET state=EXCLUDED.state, heartbeat_at=now()" >/dev/null || true; }

copy_verified() {  # $1 = source file, $2 = destination file
  [ -f "$2" ] && [ "$(stat -c %s "$1")" = "$(stat -c %s "$2")" ] && return 0
  mkdir -p "$(dirname "$2")"
  cp "$1" "$2.part" && [ "$(sha256sum < "$1")" = "$(sha256sum < "$2.part")" ] && mv "$2.part" "$2" \
    || { rm -f "$2.part"; echo "ERROR archiving $1"; return 1; }
}

where() { for d in review approved rejected published; do [ -d "$NAS/$d/$1" ] && { echo "$d"; return; }; done; }

gb() { du -sk "$1" 2>/dev/null | awk '{printf "%.2f", $1/1048576}'; }

state=idle; n=0
while true; do
  if ! mkdir -p $NAS/review $NAS/approved $NAS/rejected $NAS/published $NAS/backups $NAS/research $NAS/analytics $NAS/logs $NAS/curated/inbox 2>/dev/null; then
    echo "NAS not writable; will retry"; state=down; beat down; sleep 60; continue
  fi
  ok=1
  # 1) productions: copy finished ones into review/, move reviewed ones to their folder
  q "SELECT id, status, storage_path, coalesce(to_char(updated_at,'YYYY-MM-DD'),'') FROM productions
     WHERE status IN ('staging','awaiting_review','approved','scheduled','published','rejected')" | while IFS='|' read -r pid st path upd; do
    [ -n "$pid" ] || continue
    src="$LOCAL/work${path#/work}"
    case "$st" in
      staging|awaiting_review) dest=review ;; approved|scheduled) dest=approved ;; published) dest=published ;; rejected) dest=rejected ;;
    esac
    cur=$(where "$pid")
    if [ -n "$cur" ] && [ "$cur" != "$dest" ]; then
      mv "$NAS/$cur/$pid" "$NAS/$dest/$pid" && echo "moved $pid $cur -> $dest"
    fi
    if [ -d "$src" ]; then  # first copy, or sync files added later (e.g. a re-render after a revision)
      fail=0; new=0
      for f in $(find "$src" -type f); do
        d="$NAS/$dest/$pid${f#$src}"
        [ -f "$d" ] && [ "$(stat -c %s "$f")" = "$(stat -c %s "$d")" ] && continue
        copy_verified "$f" "$d" && new=$((new + 1)) || fail=1
      done
      [ $new -gt 0 ] && echo "archived $pid -> $dest ($new files)"
      [ $fail = 0 ] || ok=0
      # housekeeping: rejected/published projects leave emeruth N days after every file is verified on the NAS
      # (approved ones stay: the publisher uploads from the local copy)
      keep=$(q "SELECT value->>'local_keep_days_after_archive' FROM settings WHERE key='ops'"); keep=${keep:-3}
      if [ $fail = 0 ] && { [ "$st" = rejected ] || [ "$st" = published ]; } && [ -n "$upd" ] \
         && [ "$(date -d "$upd" +%s 2>/dev/null || echo 9999999999)" -lt "$(( $(date +%s) - keep * 86400 ))" ]; then
        missing=0
        for f in $(find "$src" -type f); do [ -f "$NAS/$dest/$pid${f#$src}" ] || missing=1; done
        [ $missing = 0 ] && rm -rf "$src" && echo "local copy of $pid removed (safe on NAS: $dest/)"
      fi
    fi
  done
  # 2) retention: drop the video files only; scripts, subtitles, metadata and notes stay
  days=$(q "SELECT value->>'rejected_video_days' FROM settings WHERE key='storage'"); days=${days:-30}
  find $NAS/rejected -name '*.mp4' -mtime +"$days" -delete 2>/dev/null
  pdays=$(q "SELECT value->>'published_video_days' FROM settings WHERE key='storage'"); pdays=${pdays:-30}
  find $NAS/published -name '*.mp4' -mtime +"$pdays" -delete 2>/dev/null
  # 3) backups, hourly
  if [ $((n % 60)) = 0 ]; then
    for f in $LOCAL/backups/fphouse-*.dump; do [ -f "$f" ] && { copy_verified "$f" "$NAS/backups/$(basename "$f")" || ok=0; }; done
    find $NAS/backups -name 'fphouse-*.dump' -mtime +90 -delete
  fi
  # 4) usage for the feeder's storage guard
  free_pct=$(df -P $NAS | awk 'NR==2 {gsub("%","",$5); print 100-$5}')
  q "INSERT INTO settings (key, value) VALUES ('nas_usage', jsonb_build_object('review_gb', $(gb $NAS/review), 'approved_gb', $(gb $NAS/approved),
     'rejected_gb', $(gb $NAS/rejected), 'published_gb', $(gb $NAS/published), 'free_pct', ${free_pct:-0}, 'at', now()))
     ON CONFLICT (key) DO UPDATE SET value=EXCLUDED.value, updated_at=now()" >/dev/null
  date -u +%FT%TZ > $NAS/logs/archiver-last-run
  [ $ok = 1 ] && state=idle || state=down
  beat $state
  n=$((n + 1)); sleep 60
done
