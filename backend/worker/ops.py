"""Phase 8: autonomous operation. Watchdog + daily/weekly reports, all delivered to Telegram.

watchdog: database, local LLM, NAS media server, emeruth disk, review storage cap, dead-lettered jobs, stalled
          pipeline. Each problem alerts once when it opens and once when it resolves (alerts table), never spams.
reports:  daily (production, decisions, reasons, learning, storage, cost) and weekly (adds channel verdicts,
          best arms, throughput). Saved in `reports`, shown on the dashboard, sent to Telegram.
"""
import json, os, shutil, urllib.request
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo
from psycopg.types.json import Jsonb

import budget
import llm
from production import WORK, db

DASH = os.environ.get("ADMIN_URL", "https://fphouse.ts.solcredio.net")
REVIEW = os.environ.get("DASHBOARD_URL", "https://review.solcredio.net")


def telegram(text):
    import app  # reuse the worker's sender (never logs the token)
    return app.telegram(text)


def _probe(url, timeout=8):
    try:
        with urllib.request.urlopen(url, timeout=timeout) as r:
            return r.status < 500
    except urllib.error.HTTPError as e:
        return e.code < 500
    except Exception:
        return False


# ---------- watchdog ----------

def checks(c, cfg):
    """Return {key: message or None}. None = healthy. Pure apart from the probes it reads."""
    out = {}
    free_gb = shutil.disk_usage(os.environ.get("WORK_DIR", "/work")).free / 1e9
    out["disk_local"] = None if free_gb >= cfg["local_min_free_gb"] else f"emeruth disk low: {free_gb:.1f} GB free (minimum {cfg['local_min_free_gb']} GB)"
    bridge = llm.bridge_url()
    out["llm"] = None if bridge or _probe("http://llm:8080/health") else "local LLM (llama.cpp) is not answering: scripts and titles are stalled"
    out["cli_bridge"] = ("Agy and Claude are not reachable from the server: scripts and titles wait until they are "
                         "(on emeruth: systemctl --user restart fphouse-cli-bridge)"
                         if bridge and llm.cli_subs_enabled(c) and not _probe(f"{bridge}/health") else None)
    out["media"] = None if _probe("http://media:8080/media/none") else "media server is down: review videos can't play"
    nas = (c.execute("SELECT value FROM settings WHERE key='nas_usage'").fetchone() or [None])[0]
    cap = c.execute("SELECT value FROM settings WHERE key='storage'").fetchone()[0]
    if nas:
        age = c.execute("SELECT extract(epoch FROM now() - updated_at) FROM settings WHERE key='nas_usage'").fetchone()[0]
        out["nas_archiver"] = None if age < 900 else "archiver hasn't reported for 15+ minutes: TrueNAS may be unreachable"
        out["review_cap"] = (f"review storage at {float(nas['review_gb']):.0f} of {cap['review_cap_gb']} GB: new productions are paused until you review"
                             if float(nas["review_gb"]) >= 0.95 * cap["review_cap_gb"] else None)
        out["nas_free"] = None if float(nas.get("free_pct", 100)) > cap["min_free_pct"] else f"TrueNAS share below {cap['min_free_pct']}% free"
    dead = c.execute("SELECT count(*) FROM jobs WHERE status='dead'").fetchone()[0]
    out["dead_jobs"] = None if dead == 0 else f"{dead} job(s) failed for good and need a human (retry from the dead-letter queue)"
    active = c.execute("SELECT count(*) FROM channels WHERE status='active'").fetchone()[0]
    last = c.execute("SELECT extract(epoch FROM now() - max(e.at)) / 3600 FROM events e JOIN productions p ON p.id=e.entity_id "
                     "WHERE e.entity='production' AND e.action='awaiting_review' AND p.source='auto'").fetchone()[0]
    rendering = c.execute("SELECT EXISTS (SELECT 1 FROM jobs WHERE kind='render' AND status='running')").fetchone()[0]
    paused = not llm.cli_subs_enabled(c) or bool(budget.paused_until(c))
    stalled = active and not paused and not rendering and last is not None and last > cfg["stall_hours"]
    out["pipeline_stall"] = f"no new video reached review in {last:.1f} h" if stalled else None
    down = [r[0] for r in c.execute("SELECT name FROM workers WHERE heartbeat_at < now() - interval '3 minutes' AND heartbeat_at <> 'epoch' AND name NOT LIKE '%%-noop-%%' "
                                    "AND name NOT LIKE '%%-sleep-%%' AND name NOT LIKE '%%-fail-%%'")]
    out["workers_down"] = f"workers not checking in: {', '.join(down)}" if down else None
    stuck = c.execute("SELECT count(*) FROM publications pu WHERE pu.status='uploading' AND NOT EXISTS (SELECT 1 FROM jobs j "
                      "WHERE j.kind='publish' AND j.status IN ('queued','running') AND j.payload->>'publication_id'=pu.id::text)").fetchone()[0]
    out["stuck_upload"] = f"{stuck} upload(s) stopped half way: check YouTube before publishing again" if stuck else None
    broken = _signed_out(c)
    out["youtube_auth"] = "; ".join(broken) if broken else None
    return out


def _signed_out(c):
    from publishing import NotConfigured, YouTube
    broken = []
    for (ref,) in c.execute("SELECT credential_ref FROM platform_accounts WHERE platform='youtube' AND enabled ORDER BY 1").fetchall():
        try:
            YouTube().token({"credential_ref": ref})
        except NotConfigured as e:
            broken.append(str(e))
        except Exception:
            pass  # a network blip is not a sign-in problem
    return broken


def transitions(current, opened):
    """current: {key: msg|None}; opened: set of keys already open. Returns (to_open {key: msg}, to_resolve [keys]). Pure."""
    to_open = {k: m for k, m in current.items() if m and k not in opened}
    to_resolve = [k for k in opened if not current.get(k)]
    return to_open, to_resolve


PAUSE_HOURS = 24


def evaluate_circuit_breakers(c):
    """Phase 11: Evaluate automatic safety circuit-breakers for Tier 2/3 autonomous channels.
    A pause ends by itself after PAUSE_HOURS and releases what it held; only a platform strike waits for the owner."""
    import multimodal_qa, review_bot
    row = c.execute("SELECT value FROM settings WHERE key='autonomy'").fetchone()
    cfg = row[0] if row else {}
    tripped_now = []
    channels = c.execute(
        "SELECT id, name, coalesce(autonomy_tier, 2), coalesce(circuit_breaker, '{}'::jsonb) "
        "FROM channels WHERE status='active' AND coalesce(autonomy_tier, 2) >= 2"
    ).fetchall()
    for ch_id, ch_name, tier, cb in channels:
        if (cb or {}).get("tripped"):
            strike = (cb.get("metrics") or {}).get("platform_strikes")
            if strike or datetime.now(timezone.utc) - datetime.fromisoformat(cb["tripped_at"]) < timedelta(hours=PAUSE_HOURS):
                continue
            state = {"tripped": False, "reset_at": datetime.now(timezone.utc).isoformat(), "reset_by": "watchdog"}
            c.execute("UPDATE channels SET circuit_breaker=%s WHERE id=%s", (Jsonb(state), ch_id))
            released = review_bot.release_held(c, ch_id, tier, "watchdog")
            c.execute("INSERT INTO events (actor, entity, entity_id, action, detail) VALUES ('watchdog','channel',%s,'circuit_breaker_reset',%s)",
                      (ch_id, Jsonb({"released": released})))
            telegram(f"FPHouse: automatic approvals are back on for {ch_id} ({ch_name}). {len(released)} held videos approved.")
            continue
        # 1. Recent 7-day retention vs rolling median
        rec = c.execute(
            "SELECT avg((ms.metrics->>'avg_view_pct')::float), count(*) FROM metrics_snapshots ms "
            "JOIN publications pu ON pu.id=ms.publication_id JOIN productions p ON p.id=pu.production_id "
            "WHERE p.channel_id=%s AND ms.age_bucket='7d' AND ms.metrics->>'avg_view_pct' IS NOT NULL "
            "AND ms.collected_at > now() - interval '14 days'",
            (ch_id,),
        ).fetchone()
        roll = c.execute(
            "SELECT percentile_cont(0.5) WITHIN GROUP (ORDER BY (ms.metrics->>'avg_view_pct')::float), count(*) "
            "FROM metrics_snapshots ms JOIN publications pu ON pu.id=ms.publication_id JOIN productions p ON p.id=pu.production_id "
            "WHERE p.channel_id=%s AND ms.age_bucket='7d' AND ms.metrics->>'avg_view_pct' IS NOT NULL",
            (ch_id,),
        ).fetchone()
        # 2. Recent multimodal QA rejection rate (last 72h, and only since the owner's last reset: older ones would trip it again at once)
        br = c.execute(
            "SELECT count(*), count(*) FILTER (WHERE br.decision='reject') FROM bot_reviews br "
            "JOIN productions p ON p.id=br.production_id "
            "WHERE p.channel_id=%s AND br.created_at > greatest(now() - interval '72 hours', %s::timestamptz)",
            (ch_id, (cb or {}).get("reset_at")),
        ).fetchone()
        n_br, n_rej = int(br[0] or 0), int(br[1] or 0)
        # 3. Platform strikes / policy warnings (last 7d)
        strikes = c.execute(
            "SELECT count(*) FROM events WHERE entity='channel' AND entity_id=%s "
            "AND action IN ('platform_strike','policy_warning') AND at > now() - interval '7 days'",
            (ch_id,),
        ).fetchone()[0]
        metrics = {
            "recent_7d_retention": float(rec[0]) if rec and rec[0] is not None else None,
            "recent_7d_count": int(rec[1] or 0) if rec else 0,
            "rolling_median_retention": float(roll[0]) if roll and roll[0] is not None else None,
            "rolling_count": int(roll[1] or 0) if roll else 0,
            "recent_reviews": n_br,
            "recent_rejection_rate_pct": round(100.0 * n_rej / n_br, 1) if n_br > 0 else 0.0,
            "platform_strikes": int(strikes or 0),
        }
        trip, reason = multimodal_qa.check_circuit_breaker(metrics, cfg)
        if trip:
            state = {"tripped": True, "reason": reason, "tripped_at": datetime.now(timezone.utc).isoformat(), "metrics": metrics}
            c.execute("UPDATE channels SET circuit_breaker=%s WHERE id=%s", (Jsonb(state), ch_id))
            c.execute(
                "INSERT INTO events (actor, entity, entity_id, action, detail) VALUES ('watchdog','channel',%s,'circuit_breaker_tripped',%s)",
                (ch_id, Jsonb(state)),
            )
            telegram(f"FPHouse CIRCUIT BREAKER tripped on {ch_id} ({ch_name}): {reason}. Autonomous approvals paused.\n{DASH}/portfolio")
            tripped_now.append({"channel_id": ch_id, "reason": reason})
        else:  # a review under way when the pause ended still held its video
            review_bot.release_held(c, ch_id, tier, "watchdog")
    return tripped_now


def watchdog(payload):
    with db() as c:
        cfg = c.execute("SELECT value FROM settings WHERE key='ops'").fetchone()[0]
        now = checks(c, cfg)
        opened = {r[0] for r in c.execute("SELECT key FROM alerts WHERE state='open'")}
        to_open, to_resolve = transitions(now, opened)
        for k, m in to_open.items():
            c.execute("INSERT INTO alerts (key, state, message) VALUES (%s,'open',%s) ON CONFLICT (key) DO UPDATE SET state='open', message=EXCLUDED.message, "
                      "opened_at=now(), updated_at=now()", (k, m))
            telegram(f"FPHouse alert: {m}\n{DASH}/office")
        for k, m in now.items():  # keep an open alert's text current (no new Telegram message)
            if m and k in opened:
                c.execute("UPDATE alerts SET message=%s, updated_at=now() WHERE key=%s AND message<>%s", (m, k, m))
        for k in to_resolve:
            c.execute("UPDATE alerts SET state='resolved', updated_at=now() WHERE key=%s", (k,))
            telegram(f"FPHouse resolved: {k.replace('_', ' ')} is back to normal")
        tripped = evaluate_circuit_breakers(c)
        return {"problems": [k for k, m in now.items() if m], "opened": list(to_open), "resolved": to_resolve, "circuit_breakers_tripped": tripped}


# ---------- reports ----------

def clear_curated_work(c, keep_days):
    """Drop the large local copies of finished curated videos. The upload itself stays on the NAS."""
    for (pid,) in c.execute("SELECT id FROM productions WHERE source='video' AND status IN ('published','rejected','failed') "
                            "AND updated_at < now() - make_interval(days => %s)", (keep_days,)).fetchall():
        shutil.rmtree(WORK / "curated" / pid, ignore_errors=True)

def _stats(c, since):
    q = lambda sql, *a: c.execute(sql, a).fetchone()[0]
    reasons = c.execute("SELECT unnest(reasons), count(*) FROM feedback WHERE created_at > %s GROUP BY 1 ORDER BY 2 DESC LIMIT 5", (since,)).fetchall()
    return {
        "videos_ready": q("SELECT count(*) FROM events WHERE action='awaiting_review' AND at > %s", since),
        "approved": q("SELECT count(*) FROM feedback WHERE decision='approve' AND created_at > %s", since),
        "revise": q("SELECT count(*) FROM feedback WHERE decision='revise' AND created_at > %s", since),
        "rejected": q("SELECT count(*) FROM feedback WHERE decision='reject' AND created_at > %s", since),
        "reasons": [[r, n] for r, n in reasons],
        "waiting": q("SELECT count(*) FROM productions WHERE status='awaiting_review'"),
        "in_production": q("SELECT count(*) FROM productions WHERE status NOT IN ('awaiting_review','approved','scheduled','published','rejected','failed')"),
        "published": q("SELECT count(*) FROM publications pu JOIN platform_accounts pa ON pa.id=pu.platform_account_id WHERE pa.platform<>'dryrun' AND pu.published_at > %s", since),
        "qa_failed": q("SELECT count(*) FROM jobs WHERE kind IN ('video_qa','script') AND status IN ('dead','queued') AND error IS NOT NULL AND created_at > %s", since),
        "topics_added": q("SELECT count(*) FROM topics WHERE created_at > %s", since),
        "paid_ai_usd": float(q("SELECT coalesce(sum(cost_usd),0) FROM ai_usage WHERE at > %s", since)),
        "qa_calibrations": q("SELECT count(*) FROM events WHERE action='qa_calibrated' AND at > %s", since),
        "nas": (c.execute("SELECT value FROM settings WHERE key='nas_usage'").fetchone() or [{}])[0],
    }


def render_text(kind, period, s, extra=""):
    """Plain-text report for Telegram. Pure, unit-tested."""
    reasons = ", ".join(f"{r.replace('_', ' ')} x{n}" for r, n in s["reasons"]) or "none"
    nas = s.get("nas") or {}
    lines = [
        f"FPHouse {kind} report: {period}",
        f"Ready for review: {s['videos_ready']} (waiting now: {s['waiting']}, in production: {s['in_production']})",
        f"Your decisions: {s['approved']} approved, {s['revise']} revise, {s['rejected']} rejected",
        f"Top reasons: {reasons}",
        f"Learning: {s['qa_calibrations']} QA calibration(s); {s['topics_added']} new topics researched",
        f"Published: {s['published']}",
        f"Storage: review {float(nas.get('review_gb', 0)):.1f} GB, approved {float(nas.get('approved_gb', 0)):.1f} GB",
        f"Paid AI spend: ${s['paid_ai_usd']:.2f}",
    ]
    if extra:
        lines.append(extra)
    lines.append(f"Review: {REVIEW}/review")
    return "\n".join(lines)


def report(payload):
    kind = payload["kind"]
    with db() as c:
        cfg = c.execute("SELECT value FROM settings WHERE key='ops'").fetchone()[0]
        local = datetime.now(ZoneInfo(cfg["timezone"]))
        period = local.strftime("%Y-%m-%d") if kind == "daily" else local.strftime("%G-W%V")
        if c.execute("SELECT 1 FROM reports WHERE kind=%s AND period=%s", (kind, period)).fetchone():
            return {"skipped": "already sent"}
        since = c.execute("SELECT now() - %s::interval", ("1 day" if kind == "daily" else "7 days",)).fetchone()[0]
        s = _stats(c, since)
        extra = ""
        if kind == "weekly":
            verdicts = c.execute("SELECT DISTINCT ON (channel_id) channel_id, class FROM channel_reviews ORDER BY channel_id, created_at DESC").fetchall()
            extra = "Channel verdicts: " + (", ".join(f"{ch} {cl.replace('_', ' ').lower()}" for ch, cl in verdicts) or "none yet")
            s["verdicts"] = verdicts
        body = render_text(kind, period, s, extra)
        if kind == "daily":  # job retention: finished jobs leave after N days; dead jobs and the audit log stay
            c.execute("DELETE FROM jobs WHERE status IN ('done','failed') AND finished_at < now() - make_interval(days => %s)",
                      (int(cfg.get("job_retention_days", 30)),))
        if kind == "daily":
            clear_curated_work(c, int(cfg.get("local_keep_days_after_archive", 3)))
        c.execute("INSERT INTO reports (kind, period, body, data) VALUES (%s,%s,%s,%s) ON CONFLICT DO NOTHING",
                  (kind, period, body, json.dumps(s, default=str)))
        c.commit()
        telegram(body)
        return {"kind": kind, "period": period}
