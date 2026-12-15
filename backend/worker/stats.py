"""Overview statistics: throughput from the permanent events and publications rows, gauges from a small sampled table kept 8 days."""
from psycopg.types.json import Jsonb

KEEP_DAYS = 8
RANGES = {"24h": (24, 900), "7d": (168, 3600)}  # hours shown, gauge bucket seconds
IN_PIPE = "('queued','scripting','script_qa','storyboard','assets','animating','tts','subtitles','rendering','video_qa','metadata','staging')"
# the production events are the stage names, so a stage reached is an event with that action
# Approvals and rejections are logged as review_<decision> / bot_review_<decision>, so map every action that ends in a state to its metric.
STAGE = ("CASE WHEN {e}action='awaiting_review' THEN 'produced' "
         "WHEN {e}action IN ('approved','bot_review_approve') OR ({e}action LIKE 'review\\_%%' AND {e}detail->>'to'='approved') THEN 'approved' "
         "WHEN {e}action IN ('rejected','bot_review_reject') OR ({e}action LIKE 'review\\_%%' AND {e}detail->>'to'='rejected') THEN 'rejected' "
         "WHEN {e}action IN ('failed','auto_failed') THEN 'failed' END")


def sample(c):
    """Record one gauge reading (at most one per 5 minutes across all workers) and drop anything older than KEEP_DAYS."""
    c.execute(
        f"INSERT INTO stats_samples (data) SELECT jsonb_build_object("
        f"'in_production',(SELECT count(*) FROM productions WHERE status IN {IN_PIPE}),"
        "'awaiting_review',(SELECT count(*) FROM productions WHERE status='awaiting_review'),"
        "'jobs_queued',(SELECT count(*) FROM jobs WHERE status='queued'),"
        "'jobs_running',(SELECT count(*) FROM jobs WHERE status='running'),"
        "'workers_busy',(SELECT count(*) FROM workers WHERE state='working' AND heartbeat_at > now() - interval '2 minutes'),"
        "'ai_usd',(SELECT coalesce(sum(cost_usd),0) FROM ai_usage WHERE at > now() - interval '24 hours')) "
        "WHERE NOT EXISTS (SELECT 1 FROM stats_samples WHERE at > now() - interval '5 minutes')")
    c.execute("DELETE FROM stats_samples WHERE at < now() - make_interval(days => %s)", (KEEP_DAYS,))


def _count(c, hours):
    """Rolling counts over the last `hours`, per metric."""
    ev = dict.fromkeys(["produced", "approved", "rejected", "failed"], 0)
    for stage, n in c.execute(
            f"SELECT {STAGE.format(e='')} s, count(DISTINCT entity_id) FROM events WHERE entity='production' "
            "AND at > now() - make_interval(hours => %s) GROUP BY 1", (hours,)):
        if stage:
            ev[stage] = n
    ev["uploaded"] = c.execute(
        "SELECT count(*) FROM publications WHERE status='published' AND published_at > now() - make_interval(hours => %s)", (hours,)).fetchone()[0]
    return ev


def build(c, rng="24h"):
    hours, bucket = RANGES.get(rng, RANGES["24h"])
    grid = "generate_series(date_trunc('hour', now()) - make_interval(hours => %s), date_trunc('hour', now()), interval '1 hour') g"
    series = {}
    for t, *vals in c.execute(
            f"SELECT g, " + ", ".join(f"count(DISTINCT e.entity_id) FILTER (WHERE {STAGE.format(e='e.')}='{k}')" for k in ("produced", "approved", "rejected", "failed")) +
            f" FROM {grid} LEFT JOIN events e ON e.entity='production' AND e.at >= g AND e.at < g + interval '1 hour' GROUP BY g", (hours - 1,)):
        series[t] = dict(zip(["produced", "approved", "rejected", "failed"], vals))
    up = dict(c.execute(
        f"SELECT g, count(p.id) FROM {grid} LEFT JOIN publications p ON p.status='published' AND p.published_at >= g AND p.published_at < g + interval '1 hour' GROUP BY g", (hours - 1,)).fetchall())
    jf = dict(c.execute(
        f"SELECT g, count(j.id) FROM {grid} LEFT JOIN jobs j ON j.status IN ('failed','dead') AND j.finished_at >= g AND j.finished_at < g + interval '1 hour' GROUP BY g", (hours - 1,)).fetchall())
    hourly = [{"t": t.isoformat(), **v, "uploaded": up.get(t, 0), "jobs_failed": jf.get(t, 0)} for t, v in sorted(series.items())]
    gauges = [{"t": t.isoformat(), **d} for t, d in c.execute(
        "SELECT to_timestamp(floor(extract(epoch FROM at) / %s) * %s) b, "
        "jsonb_build_object('in_production', round(avg((data->>'in_production')::numeric)), 'awaiting_review', round(avg((data->>'awaiting_review')::numeric)),"
        " 'jobs_queued', round(avg((data->>'jobs_queued')::numeric)), 'jobs_running', round(avg((data->>'jobs_running')::numeric)),"
        " 'workers_busy', round(avg((data->>'workers_busy')::numeric)), 'ai_usd', round(avg((data->>'ai_usd')::numeric), 4)) "
        "FROM stats_samples WHERE at > now() - make_interval(hours => %s) GROUP BY 1 ORDER BY 1", (bucket, bucket, hours))]
    channels = [dict(zip(["id", "name", "produced_24h", "produced_7d", "uploaded_24h", "uploaded_7d"], r)) for r in c.execute(
        "SELECT ch.id, ch.name,"
        " (SELECT count(DISTINCT e.entity_id) FROM events e JOIN productions p ON p.id=e.entity_id WHERE e.entity='production' AND e.action='awaiting_review' AND p.channel_id=ch.id AND e.at > now() - interval '24 hours'),"
        " (SELECT count(DISTINCT e.entity_id) FROM events e JOIN productions p ON p.id=e.entity_id WHERE e.entity='production' AND e.action='awaiting_review' AND p.channel_id=ch.id AND e.at > now() - interval '7 days'),"
        " (SELECT count(*) FROM publications b JOIN productions p ON p.id=b.production_id WHERE b.status='published' AND p.channel_id=ch.id AND b.published_at > now() - interval '24 hours'),"
        " (SELECT count(*) FROM publications b JOIN productions p ON p.id=b.production_id WHERE b.status='published' AND p.channel_id=ch.id AND b.published_at > now() - interval '7 days')"
        " FROM channels ch ORDER BY ch.id")]
    return {"range": rng, "windows": {"1h": _count(c, 1), "24h": _count(c, 24), "7d": _count(c, 168)},
            "hourly": hourly, "gauges": gauges, "channels": channels, "keep_days": KEEP_DAYS}
