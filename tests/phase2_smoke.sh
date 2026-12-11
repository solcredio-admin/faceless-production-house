#!/usr/bin/env bash
# Phase 2 acceptance test. Run on emeruth: bash tests/phase2_smoke.sh
# Checks: job lifecycle, idempotency, retries -> dead-letter, timeout kill, restart recovery, heartbeats, backup restore.
set -euo pipefail
cd ~/compose/fphouse
TOKEN=$(grep '^WORKER_TOKEN=' .env | cut -d= -f2)
API=http://100.97.186.49:3023
H=(-H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json")
pass=0; fail=0
ok() { echo "PASS $1"; pass=$((pass+1)); }
bad() { echo "FAIL $1"; fail=$((fail+1)); }
post() { curl -sf "${H[@]}" -d "$1" $API/jobs; }
field() { python3 -c "import json,sys; print(json.load(sys.stdin)$1)"; }
status() { curl -sf "${H[@]}" $API/jobs/$1 2>/dev/null | field "['status']" 2>/dev/null || echo unreachable; }
wait_for() { for _ in $(seq 1 ${3:-60}); do [ "$(status $1)" = "$2" ] && return 0; sleep 2; done; return 1; }

[ "$(curl -s -o /dev/null -w '%{http_code}' $API/jobs/1)" = 401 ] && ok "API rejects missing token" || bad "API rejects missing token"
curl -sf $API/health | grep -q '"ok":true' && ok "health" || bad "health"

id=$(post '{"kind":"noop","payload":{"hello":"world"}}' | field "['id']")
wait_for $id done && ok "noop job queued -> done" || bad "noop job"

k="smoke-$(date +%s)"
a=$(post "{\"kind\":\"noop\",\"idempotency_key\":\"$k\"}" | field "['id']")
b=$(post "{\"kind\":\"noop\",\"idempotency_key\":\"$k\"}" | field "['id']")
[ "$a" = "$b" ] && ok "idempotency key returns same job" || bad "idempotency ($a vs $b)"

id=$(post '{"kind":"fail","max_attempts":2}' | field "['id']")
wait_for $id dead 60 && ok "failing job retried then dead-lettered (backoff 30s)" || bad "dead-letter (status $(status $id))"
att=$(curl -sf "${H[@]}" $API/jobs/$id | field "['attempts']"); [ "$att" = 2 ] && ok "attempts counted ($att)" || bad "attempts=$att"

id=$(post '{"kind":"sleep","payload":{"seconds":60},"timeout_s":5,"max_attempts":1}' | field "['id']")
wait_for $id dead 30 && curl -sf "${H[@]}" $API/jobs/$id | grep -q "timeout after 5s" && ok "hung job killed at timeout" || bad "timeout"

id=$(post '{"kind":"sleep","payload":{"seconds":20},"max_attempts":3}' | field "['id']")
wait_for $id running 30
docker compose kill worker >/dev/null 2>&1; docker compose up -d worker >/dev/null 2>&1
echo "  worker killed mid-job; waiting for reaper (up to ~2.5 min)"
wait_for $id done 90 && ok "job survives worker crash (requeued, finished)" || bad "restart recovery (status $(status $id))"

curl -sf "${H[@]}" $API/workers | python3 -c "import json,sys; d=json.load(sys.stdin); w=d['workers']; assert w and all(x['state'] in ('idle','working') for x in w), w" \
  && ok "worker heartbeats present" || bad "heartbeats"

docker compose exec -T backup sh -c 'pg_dump -Fc -f /backups/smoke.dump && createdb fphouse_restore_test && pg_restore -d fphouse_restore_test /backups/smoke.dump && psql -tAc "select count(*) from channels" fphouse_restore_test; dropdb fphouse_restore_test; rm /backups/smoke.dump' | awk '$1 >= 4' | grep -q . \
  && ok "backup restores (channels present in restored copy)" || bad "backup restore"

echo "== $pass passed, $fail failed"; [ $fail = 0 ]
