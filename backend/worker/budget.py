"""Token usage for the dashboard, and the pause while the Agy and Claude subscriptions are used up."""
from datetime import datetime, timezone

from fastapi import APIRouter, Depends
from psycopg.types.json import Jsonb

import llm

PROVIDER = "CASE WHEN provider LIKE 'http://llm:%%' THEN 'local' ELSE provider END"
TOKENS = "coalesce(sum(coalesce(input_tokens, 0) + coalesce(output_tokens, 0)), 0)::bigint"
TODAY = "date_trunc('day', now() AT TIME ZONE 'Asia/Manila') AT TIME ZONE 'Asia/Manila'"


PAUSED = "EXISTS (SELECT 1 FROM settings cp WHERE cp.key='cli_pause' AND (cp.value->>'until')::timestamptz > now())"


def pause(c, retry_at, why):
    c.execute("INSERT INTO settings (key, value) VALUES ('cli_pause', %s) ON CONFLICT (key) DO UPDATE SET value=EXCLUDED.value, "
              "updated_at=now()", (Jsonb({"until": retry_at.isoformat(), "why": why}),))


def paused_until(c):
    """When work that needs a subscription may go on, or None when it may run now."""
    row = c.execute("SELECT value->>'until' FROM settings WHERE key='cli_pause'").fetchone()
    until = datetime.fromisoformat(row[0]) if row and row[0] else None
    return until if until and until > datetime.now(timezone.utc) else None


def tokens(c):
    def rows(sql, *names):
        return [dict(zip(names, r)) for r in c.execute(sql, ())]

    def since(start):
        return rows(f"SELECT {PROVIDER}, count(*), coalesce(sum(input_tokens), 0)::bigint, coalesce(sum(output_tokens), 0)::bigint "
                    f"FROM ai_usage WHERE at >= {start} GROUP BY 1 ORDER BY 1", "provider", "calls", "input_tokens", "output_tokens")

    return {
        "tokens": {"last_5h": since("now() - interval '5 hours'"), "today": since(TODAY), "last_7d": since("now() - interval '7 days'")},
        "daily": rows(f"SELECT to_char(at AT TIME ZONE 'Asia/Manila', 'YYYY-MM-DD'), {PROVIDER}, {TOKENS} FROM ai_usage "
                      f"WHERE at >= {TODAY} - interval '6 days' GROUP BY 1, 2 ORDER BY 1, 2", "day", "provider", "tokens"),
        "by_task": rows(f"SELECT task, {TOKENS}, count(*) FROM ai_usage WHERE at > now() - interval '7 days' "
                        "GROUP BY 1 ORDER BY 2 DESC, 1 LIMIT 8", "task", "tokens", "calls"),
        # videos without any recorded call (curated ones, for instance) would only thin out the average
        "per_video": c.execute(f"SELECT round(avg(n))::bigint FROM (SELECT {TOKENS} AS n FROM ai_usage u JOIN productions p ON p.id=u.production_id "
                               "WHERE p.status IN ('scheduled','published') AND p.updated_at > now() - interval '7 days' GROUP BY p.id) v").fetchone()[0],
    }


def rendering(c):
    queue, running, done, minutes = c.execute(
        "SELECT count(*) FILTER (WHERE status='queued'), max(payload->>'production_id') FILTER (WHERE status='running'), "
        "count(*) FILTER (WHERE status='done' AND finished_at > now() - interval '24 hours'), "
        "round(avg(extract(epoch FROM finished_at - started_at)) FILTER (WHERE status='done' AND finished_at > now() - interval '24 hours') / 60)::int "
        "FROM jobs WHERE kind='render'").fetchone()
    return {"queue": queue, "running": running, "done_24h": done, "avg_minutes": minutes}


def bridge():
    if not llm.bridge_url():
        return {"bridge": None, "error": "CLI_BRIDGE_URL is not configured"}
    try:
        return {"bridge": llm.bridge_call("/usage", timeout_s=40)}
    except (OSError, ValueError) as e:
        return {"bridge": None, "error": str(e)[:200]}


def router(pool, auth):
    api = APIRouter(dependencies=[Depends(auth)])

    @api.get("/usage")
    def usage():
        limits = bridge()   # before a connection is taken: it can be slow
        with pool.connection() as c:
            return {**limits, **tokens(c), "render": rendering(c)}

    return api
