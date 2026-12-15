#!/bin/sh
# Archiver: the only process that touches the TrueNAS share. A NAS outage stops only this loop.
#  - backups/        : verified copies of nightly DB dumps (kept 90 days)
#  - review/<pid>/   : finished projects waiting for human review (capped, see settings.storage)
#  - approved/<pid>/ : moved here on approval (uncapped until the NAS is nearly full)
#  - rejected/<pid>/ : moved here on rejection; the whole project is deleted rejected_days (3) after rejection
#  - published/<pid>/: moved here after a verified upload; renders, subtitles and metadata stay for good,
#                      the raw footage (assets/) is deleted published_raw_days (7) after publishing
#  - failed projects : nothing worth keeping, so no NAS copy; deleted from emeruth failed_days (3) after failing
#  emeruth is only a work drive: rejected/published projects leave it local_keep_days_after_archive (1) days after
#  every file is verified on the NAS, and at once when free space is under ops.local_min_free_gb.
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

older() { [ "$(date -d "$1" +%s 2>/dev/null || echo 9999999999)" -lt "$(( $(date +%s) - $2 * 86400 ))" ]; }  # $1 date, $2 days

gb() { du -sk "$1" 2>/dev/null | awk '{printf "%.2f", $1/1048576}'; }

state=idle; n=0
while true; do
  if ! mkdir -p $NAS/review $NAS/approved $NAS/rejected $NAS/published $NAS/backups $NAS/research $NAS/analytics $NAS/logs $NAS/curated/inbox 2>/dev/null; then
    echo "NAS not writable; will retry"; state=down; beat down; sleep 60; continue
  fi
  ok=1
  cfg() { q "SELECT value->>'$2' FROM settings WHERE key='$1'"; }
  rdays=$(cfg storage rejected_days); rdays=${rdays:-3}; fdays=$(cfg storage failed_days); fdays=${fdays:-3}
  rawdays=$(cfg storage published_raw_days); rawdays=${rawdays:-7}
  keep=$(cfg ops local_keep_days_after_archive); keep=${keep:-1}
  minfree=$(cfg ops local_min_free_gb); minfree=${minfree:-10}
  [ "$(df -P $LOCAL | awk 'NR==2 {print int($4/1048576)}')" -lt "$minfree" ] && { keep=0; fdays=0; echo "emeruth disk low: dropping verified and failed projects now"; }
  # 1) productions: copy finished ones into review/, move reviewed ones to their folder
  q "SELECT id, status, storage_path, coalesce(to_char(updated_at,'YYYY-MM-DD'),'') FROM productions
     WHERE status IN ('staging','awaiting_review','approved','scheduled','published','rejected','failed')" | while IFS='|' read -r pid st path upd; do
    [ -n "$pid" ] || continue
    src="$LOCAL/work${path#/work}"
    if [ "$st" = failed ]; then
      [ -d "$src" ] && older "$upd" "$fdays" && rm -rf "$src" && echo "failed project $pid removed from emeruth"
      continue
    fi
    cur=$(where "$pid")
    if [ "$st" = rejected ] && older "$upd" "$rdays"; then  # retention: rejected projects are deleted outright
      [ -n "$cur" ] && rm -rf "$NAS/$cur/$pid"; [ -d "$src" ] && rm -rf "$src"
      [ -n "$cur" ] && echo "rejected project $pid deleted (older than $rdays days)"
      continue
    fi
    if [ "$st" = published ] && older "$upd" "$rawdays"; then  # retention: uploaded files stay, raw footage goes
      [ -d "$NAS/published/$pid/assets" ] && rm -rf "$src/assets" "$NAS/published/$pid/assets" && echo "raw footage of $pid deleted"
      rm -rf "$src/assets"
    fi
    case "$st" in
      staging|awaiting_review) dest=review ;; approved|scheduled) dest=approved ;; published) dest=published ;; rejected) dest=rejected ;;
    esac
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
      if [ $fail = 0 ] && { [ "$st" = rejected ] || [ "$st" = published ]; } && [ -n "$upd" ] && older "$upd" "$keep"; then
        missing=0
        for f in $(find "$src" -type f); do [ -f "$NAS/$dest/$pid${f#$src}" ] || missing=1; done
        [ $missing = 0 ] && rm -rf "$src" && echo "local copy of $pid removed (safe on NAS: $dest/)"
      fi
    fi
  done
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
