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
#  Approved, scheduled and published projects keep only their small files on emeruth: the footage and the video leave
#  once the NAS copy matches the recorded sha256. The video comes back ops.local_fetch_hours (24) before its upload,
#  and everything comes back if the project returns to review or production.
# Usage is written to settings.nas_usage, which the feeder reads to pause new productions.
set -u
LOCAL=${LOCAL:-/local} NAS=${NAS:-/nas}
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

FOOTAGE="a.kind ~ '^scene[0-9]+_video\$'"
# A publication that still has to upload (or be retried) within the fetch window.
due() { echo "EXISTS (SELECT 1 FROM publications pu WHERE pu.production_id=p.id AND pu.status NOT IN ('published','removed')
  AND pu.scheduled_for < now() + make_interval(hours => $1))"; }
sha() { sha256sum < "$1" | cut -d' ' -f1; }

fetch_needed() {  # $1 = hours before an upload; brings back what the next steps will open
  q "SELECT DISTINCT ON (a.production_id, a.kind) a.production_id, a.path, a.sha256 FROM artifacts a JOIN productions p ON p.id=a.production_id
     WHERE (a.kind='render' AND p.status IN ('approved','scheduled') AND $(due "$1"))
        OR ((a.kind='render' OR $FOOTAGE) AND p.status NOT IN ('approved','scheduled','published','rejected','failed'))
     ORDER BY a.production_id, a.kind, a.version DESC" | while IFS='|' read -r pid path want; do
    f="$LOCAL$path"; [ -f "$f" ] && continue
    cur=$(where "$pid"); n="$NAS/$cur/$pid/${path#*/$pid/}"
    [ -n "$cur" ] && [ -f "$n" ] || continue
    mkdir -p "$(dirname "$f")"  # the temporary file sits outside work/, so it is never archived itself
    if cp "$n" "$LOCAL/.fetch.part" && [ "$(sha "$LOCAL/.fetch.part")" = "$want" ]; then
      mv "$LOCAL/.fetch.part" "$f" && echo "fetched $pid ${f##*/} from the NAS"
    else
      rm -f "$LOCAL/.fetch.part"; echo "ERROR fetching $pid ${f##*/} from the NAS"
    fi
  done
}

drop_stored() {  # $1 = hours before an upload, $2 = most files per round, so the loop and its heartbeat keep going
  q "SELECT a.production_id, a.path, a.sha256 FROM artifacts a JOIN productions p ON p.id=a.production_id
     WHERE a.path LIKE '%/' || p.id || '/%' AND p.status IN ('approved','scheduled','published')
       AND ($FOOTAGE OR (a.kind='render' AND p.status<>'published' AND NOT $(due "$1")
            AND EXISTS (SELECT 1 FROM publications pu WHERE pu.production_id=p.id)))
       AND NOT EXISTS (SELECT 1 FROM jobs j WHERE j.payload->>'production_id'=p.id AND j.status IN ('queued','running'))
     ORDER BY p.updated_at" | { left=$2; while IFS='|' read -r pid path want; do
    f="$LOCAL$path"; [ -f "$f" ] || continue
    cur=$(where "$pid"); n="$NAS/$cur/$pid/${path#*/$pid/}"
    [ -n "$cur" ] && [ -f "$n" ] || continue  # not archived yet
    if [ "$(sha "$n")" = "$want" ]; then rm -f "$f"; else echo "ERROR $pid ${f##*/}: the NAS copy differs, local copy kept"; fi
    left=$((left - 1)); [ $left -gt 0 ] || break
  done; }
}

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
  [ "$(df -P $LOCAL | awk 'NR==2 {print int($4/1048576)}')" -lt "$minfree" ] && {
    keep=0; fdays=0; echo "emeruth disk low: dropping verified, failed and stale render caches now"
    for sub in drawn chapters; do
      [ -d "$LOCAL/render/$sub" ] && find "$LOCAL/render/$sub" -mindepth 1 -maxdepth 1 -type d -mtime +0 -exec rm -rf {} +
    done
  }
  hours=$(cfg ops local_fetch_hours); hours=${hours:-24}
  fetch_needed "$hours"  # first: an upload may be minutes away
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
  drop_stored "$hours" 60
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
  [ -z "${ARCHIVER_ONCE:-}" ] || exit 0  # for test_archiver.sh
  n=$((n + 1)); sleep 60
done
