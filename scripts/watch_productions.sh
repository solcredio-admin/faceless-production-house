#!/usr/bin/env bash
# Print each production status change; nudge the feeder each minute. Exits when none are mid-pipeline.
# Run on emeruth: bash ~/fphouse-src/scripts/watch_productions.sh
cd ~/compose/fphouse
TOKEN=$(grep '^WORKER_TOKEN=' .env | cut -d= -f2)
q() { docker compose exec -T db psql -U fphouse -tAc "$1"; }
prev=""
for _ in $(seq 1 180); do
  curl -s -X POST -H "Authorization: Bearer $TOKEN" http://100.97.186.49:3023/pipeline/feed >/dev/null
  cur=$(q "select id||' '||status from productions order by id")
  diff <(echo "$prev") <(echo "$cur") | grep '^>' | sed 's/^> //'
  dead=$(q "select kind||' '||payload->>'production_id'||': '||left(error,160) from jobs where status='dead' and payload ? 'production_id' and finished_at > now() - interval '1 minute'")
  [ -n "$dead" ] && echo "DEAD $dead"
  prev=$cur
  echo "$cur" | grep -qE "scripting|storyboard| tts|subtitles" || [ -z "$cur" ] || { echo "ALL SETTLED"; break; }
  sleep 20
done
