#!/bin/sh
# Runs deploy/archiver.sh once at a time against a throwaway database and folders. Touches nothing outside the container:
#   docker run --rm -i --network none --user postgres --tmpfs /t:mode=1777 -v "$PWD:/repo:ro" --entrypoint sh postgres:17-alpine /repo/tests/archiver.sh
set -eu
export PGDATA=/t/db PGHOST=/t PGUSER=postgres PGDATABASE=postgres LOCAL=/t/local NAS=/t/nas ARCHIVER_ONCE=1
initdb -A trust >/dev/null && pg_ctl -w -o "-k /t -c listen_addresses=''" -l /t/log start >/dev/null
psql -qc "CREATE TABLE productions (id text, status text, storage_path text, updated_at timestamptz DEFAULT now());
CREATE TABLE artifacts (production_id text, kind text, version int, path text, sha256 text);
CREATE TABLE publications (production_id text, status text, scheduled_for timestamptz);
CREATE TABLE jobs (payload jsonb, status text);
CREATE TABLE settings (key text PRIMARY KEY, value jsonb, updated_at timestamptz);
CREATE TABLE workers (name text PRIMARY KEY, kind text, host text, state text, heartbeat_at timestamptz);
INSERT INTO settings VALUES ('ops', '{\"local_min_free_gb\": 0}')"
add() {  # id status hours-until-upload (or - for no publication)
  root=/work/projects/2026/12/$1; d=$LOCAL$root; mkdir -p "$d/assets" "$d/renders" "$d/metadata"
  echo "$1 clip" > "$d/assets/scene01-v1.mp4"; echo "$1 video" > "$d/renders/final-v1.mp4"
  echo "$1 thumb" > "$d/assets/thumbnail-v1.png"; echo "$1 meta" > "$d/metadata/m.json"
  psql -qc "INSERT INTO productions VALUES ('$1', '$2', '$root')"
  for a in scene01_video:assets/scene01-v1.mp4 render:renders/final-v1.mp4; do
    psql -qc "INSERT INTO artifacts VALUES ('$1', '${a%%:*}', 1, '$root/${a#*:}', '$(sha256sum < "$d/${a#*:}" | cut -d' ' -f1)')"; done
  [ "$3" = - ] || psql -qc "INSERT INTO publications VALUES ('$1', 'scheduled', now() + interval '$3 hours')"
}
run() { sh /repo/deploy/archiver.sh >> /t/out 2>&1; }
L=$LOCAL/work/projects/2026/12
check() { # words: path expected(yes|no)
  while [ $# -gt 0 ]; do [ -f "$L/$1" ] && got=yes || got=no
    [ $got = "$2" ] || { echo "FAIL: $1 expected $2, got $got"; cat /t/out; exit 1; }; shift 2; done; }

add soon scheduled 3; add later scheduled 200; add review awaiting_review -; add new approved -; add busy scheduled 200; add out published -
psql -qc "INSERT INTO jobs VALUES ('{\"production_id\": \"busy\"}', 'running')"
run
check soon/assets/scene01-v1.mp4 no soon/renders/final-v1.mp4 yes later/assets/scene01-v1.mp4 no later/renders/final-v1.mp4 no \
  review/assets/scene01-v1.mp4 yes review/renders/final-v1.mp4 yes new/assets/scene01-v1.mp4 no new/renders/final-v1.mp4 yes \
  busy/assets/scene01-v1.mp4 yes busy/renders/final-v1.mp4 yes out/assets/scene01-v1.mp4 no out/renders/final-v1.mp4 yes
for p in soon later; do check $p/assets/thumbnail-v1.png yes $p/metadata/m.json yes; done
[ "$(cat $NAS/approved/later/assets/scene01-v1.mp4)" = "later clip" ]
echo "ok: only what is needed stays, small files always stay"

psql -qc "UPDATE publications SET scheduled_for = now() + interval '20 minutes' WHERE production_id='later'"; run
check later/renders/final-v1.mp4 yes later/assets/scene01-v1.mp4 no; [ "$(cat $L/later/renders/final-v1.mp4)" = "later video" ]
echo "ok: the video returns before its upload"

psql -qc "UPDATE publications SET status='failed', scheduled_for = now() - interval '5 hours' WHERE production_id='later'"; run
check later/renders/final-v1.mp4 yes; echo "ok: a failed upload keeps its video for the retry"

psql -qc "UPDATE productions SET status='awaiting_review' WHERE id='soon'"; run
check soon/renders/final-v1.mp4 yes soon/assets/scene01-v1.mp4 yes; [ -f $NAS/review/soon/assets/scene01-v1.mp4 ] || { run; [ -f $NAS/review/soon/assets/scene01-v1.mp4 ]; }
echo "ok: a project back in review gets its footage back"

add bad scheduled 200; mkdir -p $NAS/approved/bad/renders $NAS/approved/bad/assets; echo "bad vidEo" > $NAS/approved/bad/renders/final-v1.mp4; run
check bad/renders/final-v1.mp4 yes bad/assets/scene01-v1.mp4 no; grep -q "NAS copy differs" /t/out
echo "ok: a damaged NAS copy never replaces the local file"
rm $L/bad/renders/final-v1.mp4; psql -qc "UPDATE publications SET scheduled_for = now() WHERE production_id='bad'"; run
check bad/renders/final-v1.mp4 no; grep -q "ERROR fetching bad" /t/out; echo "ok: a damaged copy is never fetched"

add gone scheduled 200; mv $NAS /t/away; : > $NAS; timeout 5 sh /repo/deploy/archiver.sh >> /t/out 2>&1 || true
check gone/renders/final-v1.mp4 yes gone/assets/scene01-v1.mp4 yes; echo "ok: nothing is removed while the NAS is away"
rm $NAS; mv /t/away $NAS; run; check gone/renders/final-v1.mp4 no; echo "ok: carries on when the NAS returns"
