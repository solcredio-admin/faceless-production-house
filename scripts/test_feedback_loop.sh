#!/usr/bin/env bash
# Live check of the feedback loop on one production; removes its own feedback row afterwards.
# Run on emeruth: bash ~/fphouse-src/scripts/test_feedback_loop.sh P-2026-11-0002
set -euo pipefail
cd ~/compose/fphouse
PID=$1
TOKEN=$(grep '^WORKER_TOKEN=' .env | cut -d= -f2)
API=http://100.97.186.49:3023
H=(-H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json")
q() { docker compose exec -T db psql -U fphouse -tAc "$1"; }

echo "bad tag rejected: $(curl -s -o /dev/null -w '%{http_code}' "${H[@]}" -d '{"decision":"revise","reasons":["nope"],"reviewer":"test"}' $API/productions/$PID/review)"
echo "reason required:  $(curl -s -o /dev/null -w '%{http_code}' "${H[@]}" -d '{"decision":"reject","reviewer":"test"}' $API/productions/$PID/review)"
before=$(q "select max(version) from artifacts where production_id='$PID' and kind='script'")
curl -s "${H[@]}" -d '{"decision":"revise","reasons":["weak_hook"],"notes":"TEST: open with the fact that light takes about a day to reach it","reviewer":"loop-test"}' $API/productions/$PID/review; echo
for _ in $(seq 1 40); do
  curl -s -o /dev/null -X POST "${H[@]}" $API/pipeline/feed
  [ "$(q "select max(version) from artifacts where production_id='$PID' and kind='script'")" -gt "$before" ] && break
  sleep 6
done
echo "--- lessons applied to the new script:"
q "select meta->'lessons_applied' from artifacts where production_id='$PID' and kind='script' order by version desc limit 1"
echo "--- old opening: $(q "select split_part(meta->>'text', '.', 1) from artifacts where production_id='$PID' and kind='script' and version=$before")"
echo "--- new opening: $(q "select split_part(meta->>'text', '.', 1) from artifacts where production_id='$PID' and kind='script' order by version desc limit 1")"
q "delete from feedback where reviewer='loop-test'" >/dev/null && echo "test feedback removed"
