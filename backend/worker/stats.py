"""Overview statistics: throughput from the permanent events and publications rows, gauges from a small sampled table kept 8 days."""
from psycopg.types.json import Jsonb

KEEP_DAYS = 8
RANGES = {"24h": (24, 900, "hour"), "7d": (168, 3600, "hour"), "30d": (720, 14400, "day")}  # hours shown, gauge bucket seconds, series step
IN_PIPE = "('ingest','transcribe','detect','queued','scripting','script_qa','storyboard','assets','animating','tts','subtitles','rendering','video_qa','metadata','staging')"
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
    hours, bucket, step = RANGES.get(rng, RANGES["24h"])
    if step == "day":
        days = max(1, hours // 24)
        grid = "generate_series(date_trunc('day', now()) - make_interval(days => %s), date_trunc('day', now()), interval '1 day') g"
        span_arg, span_sql = days - 1, "interval '1 day'"
    else:
        grid = "generate_series(date_trunc('hour', now()) - make_interval(hours => %s), date_trunc('hour', now()), interval '1 hour') g"
        span_arg, span_sql = hours - 1, "interval '1 hour'"

    series = {}
    for t, *vals in c.execute(
            f"SELECT g, " + ", ".join(f"count(DISTINCT e.entity_id) FILTER (WHERE {STAGE.format(e='e.')}='{k}')" for k in ("produced", "approved", "rejected", "failed")) +
            f" FROM {grid} LEFT JOIN events e ON e.entity='production' AND e.at >= g AND e.at < g + {span_sql} GROUP BY g", (span_arg,)):
        series[t] = dict(zip(["produced", "approved", "rejected", "failed"], vals))
    up = dict(c.execute(
        f"SELECT g, count(p.id) FROM {grid} LEFT JOIN publications p ON p.status='published' AND p.published_at >= g AND p.published_at < g + {span_sql} GROUP BY g", (span_arg,)).fetchall())
    jf = dict(c.execute(
        f"SELECT g, count(j.id) FROM {grid} LEFT JOIN jobs j ON j.status IN ('failed','dead') AND j.finished_at >= g AND j.finished_at < g + {span_sql} GROUP BY g", (span_arg,)).fetchall())
    hourly = [{"t": t.isoformat(), **v, "uploaded": up.get(t, 0), "jobs_failed": jf.get(t, 0)} for t, v in sorted(series.items())]

    gauges = [{"t": t.isoformat(), **d} for t, d in c.execute(
        "SELECT to_timestamp(floor(extract(epoch FROM at) / %s) * %s) b, "
        "jsonb_build_object('in_production', round(avg((data->>'in_production')::numeric)), 'awaiting_review', round(avg((data->>'awaiting_review')::numeric)),"
        " 'jobs_queued', round(avg((data->>'jobs_queued')::numeric)), 'jobs_running', round(avg((data->>'jobs_running')::numeric)),"
        " 'workers_busy', round(avg((data->>'workers_busy')::numeric)), 'ai_usd', round(avg((data->>'ai_usd')::numeric), 4)) "
        "FROM stats_samples WHERE at > now() - make_interval(hours => %s) GROUP BY 1 ORDER BY 1", (bucket, bucket, hours))]

    channels = [dict(zip(["id", "name", "status", "produced_24h", "produced_7d", "produced_30d",
                          "uploaded_24h", "uploaded_7d", "uploaded_30d",
                          "approved_7d", "rejected_7d", "views_7d", "avg_view_pct_7d", "hook_retention_7d", "revenue_7d"], r)) for r in c.execute(
        "SELECT ch.id, ch.name, ch.status,"
        " (SELECT count(DISTINCT e.entity_id) FROM events e JOIN productions p ON p.id=e.entity_id WHERE e.entity='production' AND e.action='awaiting_review' AND p.channel_id=ch.id AND e.at > now() - interval '24 hours'),"
        " (SELECT count(DISTINCT e.entity_id) FROM events e JOIN productions p ON p.id=e.entity_id WHERE e.entity='production' AND e.action='awaiting_review' AND p.channel_id=ch.id AND e.at > now() - interval '7 days'),"
        " (SELECT count(DISTINCT e.entity_id) FROM events e JOIN productions p ON p.id=e.entity_id WHERE e.entity='production' AND e.action='awaiting_review' AND p.channel_id=ch.id AND e.at > now() - interval '30 days'),"
        " (SELECT count(*) FROM publications b JOIN productions p ON p.id=b.production_id WHERE b.status='published' AND p.channel_id=ch.id AND b.published_at > now() - interval '24 hours'),"
        " (SELECT count(*) FROM publications b JOIN productions p ON p.id=b.production_id WHERE b.status='published' AND p.channel_id=ch.id AND b.published_at > now() - interval '7 days'),"
        " (SELECT count(*) FROM publications b JOIN productions p ON p.id=b.production_id WHERE b.status='published' AND p.channel_id=ch.id AND b.published_at > now() - interval '30 days'),"
        " (SELECT count(*) FROM feedback f WHERE f.channel_id=ch.id AND f.decision='approve' AND f.created_at > now() - interval '7 days'),"
        " (SELECT count(*) FROM feedback f WHERE f.channel_id=ch.id AND f.decision='reject' AND f.created_at > now() - interval '7 days'),"
        " (SELECT coalesce(sum((ms.metrics->>'views')::numeric), 0) FROM metrics_snapshots ms JOIN publications pu ON pu.id=ms.publication_id JOIN platform_accounts pa ON pa.id=pu.platform_account_id WHERE pa.channel_id=ch.id AND pa.platform<>'dryrun' AND ms.age_bucket='7d'),"
        " (SELECT round(avg((ms.metrics->>'avg_view_pct')::numeric), 1) FROM metrics_snapshots ms JOIN publications pu ON pu.id=ms.publication_id JOIN platform_accounts pa ON pa.id=pu.platform_account_id WHERE pa.channel_id=ch.id AND pa.platform<>'dryrun' AND ms.age_bucket='7d' AND ms.metrics ? 'avg_view_pct'),"
        " (SELECT round(avg((ms.metrics->>'hook_retention')::numeric) * 100, 1) FROM metrics_snapshots ms JOIN publications pu ON pu.id=ms.publication_id JOIN platform_accounts pa ON pa.id=pu.platform_account_id WHERE pa.channel_id=ch.id AND pa.platform<>'dryrun' AND ms.age_bucket='7d' AND ms.metrics ? 'hook_retention'),"
        " (SELECT round(coalesce(sum((ms.metrics->>'estimatedRevenue')::numeric), 0), 2) FROM metrics_snapshots ms JOIN publications pu ON pu.id=ms.publication_id JOIN platform_accounts pa ON pa.id=pu.platform_account_id WHERE pa.channel_id=ch.id AND pa.platform<>'dryrun' AND ms.age_bucket='7d')"
        " FROM channels ch ORDER BY ch.id")]
    for ch in channels:
        for k in ("views_7d", "avg_view_pct_7d", "hook_retention_7d", "revenue_7d"):
            if ch[k] is not None:
                ch[k] = float(ch[k])

    pipeline = dict(c.execute("SELECT status, count(*) FROM productions GROUP BY status").fetchall())

    stage_health = [dict(zip(["kind", "done", "failed", "queued", "running", "avg_s"], r)) for r in c.execute(
        "SELECT kind,"
        " count(*) FILTER (WHERE status='done' AND finished_at > now() - make_interval(hours => %s)),"
        " count(*) FILTER (WHERE status IN ('failed','dead') AND coalesce(finished_at, created_at) > now() - make_interval(hours => %s)),"
        " count(*) FILTER (WHERE status='queued'),"
        " count(*) FILTER (WHERE status='running'),"
        " round(avg(extract(epoch FROM finished_at - started_at)) FILTER (WHERE status='done' AND started_at IS NOT NULL AND finished_at > now() - make_interval(hours => %s))::numeric, 1)"
        " FROM jobs WHERE kind NOT IN ('noop','sleep','fail') GROUP BY kind ORDER BY 4 DESC, 2 DESC, kind",
        (hours, hours, hours))]
    for s in stage_health:
        if s["avg_s"] is not None:
            s["avg_s"] = float(s["avg_s"])

    human_fb = dict(c.execute(
        "SELECT decision, count(*) FROM feedback WHERE created_at > now() - make_interval(hours => %s) GROUP BY decision", (hours,)).fetchall())
    bot_fb = dict(c.execute(
        "SELECT decision, count(*) FROM bot_reviews WHERE created_at > now() - make_interval(hours => %s) GROUP BY decision", (hours,)).fetchall())
    reasons = [[r, n] for r, n in c.execute(
        "SELECT r.reason, count(*) FROM feedback f CROSS JOIN LATERAL unnest(f.reasons) AS r(reason) "
        "WHERE f.created_at > now() - make_interval(hours => %s) GROUP BY r.reason ORDER BY 2 DESC LIMIT 10", (hours,)).fetchall()]
    visuals = dict(c.execute(
        "SELECT coalesce(visuals, 'unassigned'), count(*) FROM productions WHERE created_at > now() - make_interval(hours => %s) GROUP BY 1", (hours,)).fetchall())

    return {
        "range": rng,
        "step": step,
        "windows": {"1h": _count(c, 1), "24h": _count(c, 24), "7d": _count(c, 168), "30d": _count(c, 720)},
        "hourly": hourly,
        "gauges": gauges,
        "channels": channels,
        "pipeline": pipeline,
        "stage_health": stage_health,
        "reviews": {"human": human_fb, "bot": bot_fb, "reasons": reasons},
        "visuals": visuals,
        "keep_days": KEEP_DAYS,
    }
