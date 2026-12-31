"""FPHouse worker: job API for n8n + a Postgres-backed job runner.

n8n POSTs /jobs and polls /jobs/{id}. Runners claim jobs with SKIP LOCKED, run each one in a
child process (so a hung job can be killed at its timeout), retry immediately, and dead-letter
after max_attempts. Heartbeats go to the workers table; a reaper requeues jobs whose worker died.
"""
import hmac, json, logging, multiprocessing as mp, os, socket, threading, time
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal

from fastapi import Depends, FastAPI, Header, HTTPException, Request
from psycopg.types.json import Jsonb
from psycopg_pool import ConnectionPool
from pydantic import BaseModel, Field

import curated
import curated_api
import styles_api
import trends_api
import curated_stages
import handlers
import longform
import remote
import revise
import stats
from notifications import notify_review_decision, telegram
from production import TALK

log = logging.getLogger("fphouse")
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")

DB_URL = os.environ["DATABASE_URL"]
TOKEN = os.environ["WORKER_TOKEN"]
HOST = os.environ.get("WORKER_HOST", socket.gethostname())
# "kind:concurrency,..." sets runners per job kind. "a+b:1" shares one runner between two kinds.
KINDS = dict((k, int(n)) for k, n in (p.split(":") for p in os.environ.get("WORKER_KINDS", "noop:1,sleep:1,fail:1").split(",")))
if not any("bot_review" in group.split("+") for group in KINDS):
    heavy = next((group for group in KINDS if "metadata" in group.split("+")), None)
    if heavy:
        KINDS[f"{heavy}+bot_review"] = KINDS.pop(heavy)
    else:
        KINDS["bot_review"] = 1
# While the dashboard's "Mac renderer" switch is on, these go to the Mac; the server takes them back when it is off.
MAC_KINDS = ("render", "curated_storyboard")
ENABLED = {k for group in KINDS for k in group.split("+")}
# Curated stages get their own runner (even when WORKER_KINDS predates them), so a long upload never delays CH videos.
if "ingest" not in ENABLED:
    KINDS["ingest+transcribe+detect+curated_storyboard"] = 1
    ENABLED |= {"ingest", "transcribe", "detect", "curated_storyboard"}
if "style_reference" not in ENABLED:  # its own runner: a long download never delays videos
    KINDS["style_reference"] = 1
    ENABLED.add("style_reference")
if "curated_storyboard" not in ENABLED:  # WORKER_KINDS may name ingest yet predate the server-side storyboard
    KINDS["curated_storyboard"] = 1
    ENABLED.add("curated_storyboard")
if "trend_radar" not in ENABLED:  # Phase 9: Trend Radar + Outlier Extractor share one lightweight runner
    KINDS["trend_radar+outlier_scan"] = 1
    ENABLED |= {"trend_radar", "outlier_scan"}
if "clips" not in ENABLED:  # Phase 12: cut Shorts from episodes and test their thumbnails
    KINDS["clips+package_test"] = 1
    ENABLED |= {"clips", "package_test"}
MIGRATIONS = Path(os.environ.get("MIGRATIONS_DIR", "/app/migrations"))
NOTIFY_URL = os.environ.get("NOTIFY_WEBHOOK_URL")  # optional n8n webhook for dead jobs
HEARTBEAT_S, LOST_AFTER_S, POLL_S = 10, 90, 2

pool = ConnectionPool(DB_URL, min_size=1, max_size=8, open=False)


def migrate():
    with pool.connection() as c:
        c.execute("CREATE TABLE IF NOT EXISTS schema_migrations (name text PRIMARY KEY, applied_at timestamptz NOT NULL DEFAULT now())")
        c.execute("SELECT pg_advisory_lock(42)")  # one migrator at a time
        try:
            done = {r[0] for r in c.execute("SELECT name FROM schema_migrations")}
            for f in sorted(MIGRATIONS.glob("*.sql")):
                if f.name in done:
                    continue
                with c.transaction():
                    c.execute(f.read_text())
                    c.execute("INSERT INTO schema_migrations (name) VALUES (%s)", (f.name,))
                log.info("applied migration %s", f.name)
        finally:
            c.execute("SELECT pg_advisory_unlock(42)")


def event(c, actor, entity, entity_id, action, detail=None):
    c.execute("INSERT INTO events (actor, entity, entity_id, action, detail) VALUES (%s,%s,%s,%s,%s)",
              (actor, entity, str(entity_id), action, Jsonb(detail) if detail is not None else None))


# ---------- runner ----------

def _child(kind, payload, q):
    try:
        q.put(("ok", handlers.REGISTRY[kind](payload)))
    except Exception as e:  # report, parent decides retry vs dead
        q.put(("err", f"{type(e).__name__}: {e}"))


def finish(job, ok, result=None, error=None, worker=None):
    with pool.connection() as c:
        if ok:
            c.execute("UPDATE jobs SET status='done', result=%s, error=NULL, finished_at=now() WHERE id=%s", (Jsonb(result), job["id"]))
            event(c, worker, "job", job["id"], "done")
            return
        dead = job["attempts"] >= job["max_attempts"]
        c.execute("UPDATE jobs SET status=%s, error=%s, run_after=now(), "
                  "finished_at=CASE WHEN %s THEN now() END WHERE id=%s",
                  ("dead" if dead else "queued", error, dead, job["id"]))
        event(c, worker, "job", job["id"], "dead" if dead else "retry", {"error": error, "attempt": job["attempts"]})
    if dead:
        log.error("job %s dead: %s", job["id"], error)
        if not (job["kind"] in ("publish", "verify") and str(error).startswith("NotConfigured") and "youtube" in str(error).lower()):
            notify({"job_id": job["id"], "kind": job["kind"], "error": error})  # sign-in trouble is the watchdog's alert


def _post(url, body):
    import urllib.request
    urllib.request.urlopen(urllib.request.Request(url, json.dumps(body).encode(), {"Content-Type": "application/json"}), timeout=10)


def notify(body):
    telegram(f"FPHouse: job {body['job_id']} ({body['kind']}) failed for good.\n{body['error']}\nRetry: POST /jobs/{body['job_id']}/retry")
    if NOTIFY_URL:
        try:
            _post(NOTIFY_URL, body)
        except Exception as e:
            log.warning("notify webhook failed: %s", e)


def set_worker(c, name, kind, state, job_id=None, host=None):
    c.execute("INSERT INTO workers (name, kind, host, state, current_job, heartbeat_at) VALUES (%s,%s,%s,%s,%s,now()) "
              "ON CONFLICT (name) DO UPDATE SET kind=CASE WHEN EXCLUDED.state='idle' THEN EXCLUDED.kind ELSE workers.kind END, state=EXCLUDED.state, current_job=EXCLUDED.current_job, heartbeat_at=now()",
              (name, kind, host or HOST, state, job_id))


def claim(name, kind, host=None, auto_only=False):
    with pool.connection() as c:
        row = c.execute(
            "UPDATE jobs SET status='running', attempts=attempts+1, worker=%s, heartbeat_at=now(), started_at=now() "
            "WHERE id=(SELECT id FROM jobs WHERE status='queued' AND kind = ANY(%s) AND run_after<=now() "
            # only the Mac has Blender: this server leaves Blender productions queued for it (it takes the stock ones)
            "AND (%s::text IS NOT NULL OR kind<>'render' OR NOT EXISTS (SELECT 1 FROM productions p "
            "WHERE p.id=jobs.payload->>'production_id' AND p.visuals='blender')) "
            # auto_only: curated uploads keep the Mac's Blender text layer, so the server leaves them to it
            "AND (NOT %s OR kind<>'render' OR (SELECT source FROM productions p WHERE p.id=jobs.payload->>'production_id')='auto') "
            "ORDER BY (%s::text IS NOT NULL AND EXISTS (SELECT 1 FROM productions p WHERE p.id=jobs.payload->>'production_id' AND p.visuals='blender')) DESC, priority, id "
            "FOR UPDATE SKIP LOCKED LIMIT 1) "
            "RETURNING id, kind, payload, attempts, max_attempts, timeout_s", (name, kind.split("+"), host, auto_only, host)).fetchone()
        if row:
            job = dict(zip(["id", "kind", "payload", "attempts", "max_attempts", "timeout_s"], row))
            set_worker(c, name, kind, "working", job["id"], host)
            event(c, name, "job", job["id"], "start", {"attempt": job["attempts"]})
            return job
        set_worker(c, name, kind, "idle", host=host)


def run_job(name, job):
    q = mp.Queue()
    p = mp.Process(target=_child, args=(job["kind"], job["payload"], q), daemon=True)
    p.start()
    deadline = time.time() + job["timeout_s"]
    while p.is_alive() and time.time() < deadline:
        p.join(HEARTBEAT_S)
        with pool.connection() as c:
            c.execute("UPDATE jobs SET heartbeat_at=now() WHERE id=%s", (job["id"],))
            set_worker(c, name, job["kind"], "working", job["id"])
    if p.is_alive():
        p.kill()
        p.join()
        return finish(job, False, error=f"timeout after {job['timeout_s']}s", worker=name)
    try:
        status, value = q.get(timeout=5)
    except Exception:
        return finish(job, False, error=f"child exited with code {p.exitcode} and no result", worker=name)
    finish(job, status == "ok", result=value if status == "ok" else None, error=None if status == "ok" else value, worker=name)


# Minutes a render may wait for the Mac before this machine renders it itself (0 = wait for the Mac forever).
FALLBACK_MIN = float(os.environ.get("REMOTE_FALLBACK_MIN", "15"))
# 1: this server also renders auto productions while the Mac is on (the stock ones); 0: it leaves every render to the Mac.
BESIDE_MAC = os.environ.get("SERVER_RENDERS_BESIDE_MAC", "1") == "1"


def claim_if_remote_away(name, kind):
    """A render job, but only if one has waited FALLBACK_MIN and no remote renderer was heard from in that time."""
    with pool.connection() as c:
        needed = c.execute(
            "SELECT EXISTS (SELECT 1 FROM jobs WHERE kind=%s AND status='queued' AND run_after < now() - make_interval(secs => %s)) "
            "AND NOT EXISTS (SELECT 1 FROM workers WHERE %s = ANY(string_to_array(kind, '+')) AND host<>%s AND heartbeat_at > now() - make_interval(secs => %s))",
            (kind, FALLBACK_MIN * 60, kind, HOST, FALLBACK_MIN * 60)).fetchone()[0]
    return claim(name, kind) if needed else None


def mac_renders(c):
    """The 'Mac renderer' switch in the dashboard. On until it is switched off."""
    row = c.execute("SELECT value->>'enabled' FROM settings WHERE key='mac_render'").fetchone()
    return not row or row[0] == "true"


def cli_subs_on(c):
    """Global kill switch for Claude & Agy CLI subscriptions (settings.cli_subs). On until switched off."""
    row = c.execute("SELECT value->>'enabled' FROM settings WHERE key='cli_subs'").fetchone()
    return not row or row[0] == "true"


# sent back by a person (or `fph revise`): such a Blender video is never redone with stock footage, it waits for the Mac.
# The bot's own repairs are not: nobody asked for Blender, and they would wait forever while the Mac is off.
REVISED = ("(EXISTS (SELECT 1 FROM feedback f WHERE f.production_id=p.id AND f.decision='revise' AND f.reviewer<>'quality-bot') "
           "OR EXISTS (SELECT 1 FROM events e WHERE e.entity='production' AND e.entity_id=p.id AND e.action='revision' AND e.actor<>'quality-bot'))")
WAITS = f"({REVISED} OR {TALK})"  # never redone with stock footage


# The Mac renderer is switched on and was heard from in the last 5 minutes.
MAC_HERE = ("(coalesce((SELECT value->>'enabled' FROM settings WHERE key='mac_render'), 'true') = 'true' "
            f"AND EXISTS (SELECT 1 FROM workers w WHERE w.host<>'{HOST}' AND 'render' = ANY(string_to_array(w.kind, '+')) AND w.heartbeat_at > now() - interval '5 minutes'))")


def release_from_mac(c):
    """The Mac is an add-on: while it is switched off or away, Blender work waiting for it goes back to the assets stage
    and is redone here with stock footage. Revisions and conversations are not: they stay queued for the Mac.
    A job the Mac is still running is left alone until the reaper frees it."""
    if mac_renders(c) and cli_subs_on(c) and (FALLBACK_MIN <= 0 or c.execute(
            "SELECT EXISTS (SELECT 1 FROM workers WHERE 'render' = ANY(string_to_array(kind, '+')) AND host<>%s "
            "AND heartbeat_at > now() - make_interval(secs => %s))", (HOST, FALLBACK_MIN * 60)).fetchone()[0]):
        return []
    pids = [r[0] for r in c.execute(
        "UPDATE productions p SET visuals='stock', status='assets', updated_at=now() WHERE p.visuals='blender' "
        "AND p.status IN ('assets','animating','rendering') AND NOT EXISTS (SELECT 1 FROM jobs j "
        "WHERE j.status='running' AND j.payload->>'production_id'=p.id) AND NOT " + WAITS + " RETURNING p.id").fetchall()]
    if pids:
        c.execute("UPDATE jobs SET status='failed', error='Mac away: redone here with stock footage' WHERE status IN ('queued','dead') "
                  "AND kind IN ('assets','animate','render') AND payload->>'production_id' = ANY(%s)", (pids,))
        for pid in pids:
            event(c, "feeder", "production", pid, "mac_fallback")
        log.info("Mac away, redoing with stock footage: %s", pids)
    return pids


def claim_local(name, group):
    """The server's own runners. Switched on: auto renders run here beside the Mac (Blender ones stay queued for it, see claim);
    the rest of MAC_KINDS is left to the Mac unless it has been away FALLBACK_MIN. Switched off: do everything here."""
    kinds = group.split("+")
    if shared := [k for k in kinds if k in MAC_KINDS]:
        with pool.connection() as c:
            on = mac_renders(c)
        if on:
            if BESIDE_MAC and "render" in shared and (job := claim(name, "render", auto_only=True)):
                return job
            for kind in shared:
                if FALLBACK_MIN > 0 and (job := claim_if_remote_away(name, kind)):
                    return job
                kinds.remove(kind)
            if not kinds:
                with pool.connection() as c:
                    set_worker(c, name, group, "idle")  # still alive: the watchdog watches this heartbeat
                return None
    return claim(name, "+".join(kinds))


def runner(name, kind, stop, take=None):
    while not stop.is_set():
        try:
            job = (take or claim_local)(name, kind)
            if job:
                run_job(name, job)
                continue
        except Exception:
            log.exception("runner %s error", name)
        stop.wait(POLL_S)


def reap(c):
    """Requeue jobs whose worker stopped heartbeating, or kept heartbeating past the job's time limit (a hung Mac)."""
    rows = c.execute(
        "UPDATE jobs SET status = CASE WHEN attempts >= max_attempts THEN 'dead' ELSE 'queued' END, "
        "error='worker lost (no heartbeat or over its time limit)', run_after=now() "
        "WHERE status='running' AND (heartbeat_at < now() - make_interval(secs => %s) "
        "OR started_at < now() - make_interval(secs => timeout_s + %s)) RETURNING id, status",
        (LOST_AFTER_S, LOST_AFTER_S)).fetchall()
    for jid, st in rows:
        event(c, "reaper", "job", jid, "lost", {"now": st})
    c.execute("UPDATE workers SET state='down', current_job=NULL WHERE heartbeat_at < now() - make_interval(secs => %s)", (LOST_AFTER_S,))


def reaper(stop):
    while not stop.is_set():
        try:
            with pool.connection() as c:
                reap(c)
        except Exception:
            log.exception("reaper error")
        stop.wait(30)


# ---------- feeder: pull-based pipeline ----------
# Each stage says when its input pool has work. The feeder queues one job per (kind, payload) at a time,
# so stages run continuously in the background and each one fills the pool the next stage pulls from.
# Add a stage here when its handler exists (script, tts, render...).
STAGES = [
    ("research",  # keep each channel's QA-passed topic pool at target; politely rate-limited per channel
     "SELECT jsonb_build_object('channel_id', ch.id) FROM channels ch, settings s WHERE s.key='pipeline' "
     "AND ch.status NOT IN ('retired','paused') AND (ch.strategy ? 'wikipedia_categories' OR ch.strategy ? 'rss') "
     # count the same pool production draws from: QA-passed, unused, at or above the production threshold
     "AND (SELECT count(*) FROM topics t, settings ct WHERE ct.key='content' AND t.channel_id=ch.id AND t.status IN ('candidate','research','approved') "
     "     AND (t.qa->>'passed')::boolean AND t.score >= (ct.value->>'min_topic_score')::numeric "
     "     AND t.id NOT IN (SELECT topic_id FROM productions)) < (s.value->>'topic_pool_target')::int "
     "AND NOT EXISTS (SELECT 1 FROM jobs j WHERE j.kind='research' AND j.payload->>'channel_id'=ch.id "
     "  AND (j.status IN ('queued','running') OR j.created_at > now() - make_interval(hours => (s.value->>'research_min_interval_h')::int)))"),
    ("topic_qa",  # QA anything scored but not yet checked
     "SELECT '{}'::jsonb WHERE EXISTS (SELECT 1 FROM topics WHERE qa IS NULL)"),
    ("start_production",  # active channels only; boost in-flight cap by +2/channel while remote Mac renderer is online
     "SELECT jsonb_build_object('channel_id', ch.id) FROM channels ch, settings s WHERE s.key='content' AND ch.status='active' "
     "AND (SELECT count(*) FROM productions p WHERE p.channel_id=ch.id AND p.source='auto' AND p.status NOT IN ('published','rejected','failed','approved','scheduled','awaiting_review') "
     # a video waiting for an absent Mac holds no slot: two of them stopped CH02 for two weeks
     # (conversations do: all of that channel's videos wait, so without a limit AI news would pile up and go stale)
     f"    AND NOT (p.visuals IS NOT DISTINCT FROM 'blender' AND p.status='rendering' AND NOT {MAC_HERE} AND NOT {TALK})) "
     f"    < ((s.value->>'max_in_flight_per_channel')::int + CASE WHEN {MAC_HERE} THEN 2 ELSE 0 END) "
     # videos waiting for the owner don't stop production until they pile up
     "AND (SELECT count(*) FROM productions p WHERE p.channel_id=ch.id AND p.source='auto' AND p.status='awaiting_review') "
     "    < coalesce((s.value->>'max_awaiting_review')::int, 10) "
     # storage guard: unreviewed videos on the NAS stay under the cap, and the NAS keeps a free margin
     "AND coalesce((SELECT (u.value->>'review_gb')::numeric < (g.value->>'review_cap_gb')::numeric "
     "     AND (u.value->>'free_pct')::numeric > (g.value->>'min_free_pct')::numeric "
     "     FROM settings u, settings g WHERE u.key='nas_usage' AND g.key='storage'), true) "
     "AND EXISTS (SELECT 1 FROM topics t WHERE t.channel_id=ch.id AND t.status IN ('candidate','research','approved') AND (t.qa->>'passed')::boolean "
     "    AND (t.status='approved' OR (NOT coalesce((s.value->>'require_topic_approval')::boolean, false) AND t.score >= (s.value->>'min_topic_score')::numeric)) "
     "    AND t.id NOT IN (SELECT topic_id FROM productions))"),
] + [("storyboard", "SELECT jsonb_build_object('production_id', id) FROM productions WHERE status='storyboard' AND source<>'video'"),
     ("curated_storyboard", "SELECT jsonb_build_object('production_id', id) FROM productions WHERE status='storyboard' AND source='video'")
] + [(stage, f"SELECT jsonb_build_object('production_id', id) FROM productions WHERE status='{status}'")
     for stage, status in [("ingest", "ingest"), ("transcribe", "transcribe"), ("detect", "detect"), ("script", "scripting"), ("tts", "tts"), ("subtitles", "subtitles"),
                           ("assets", "assets"), ("animate", "animating"), ("render", "rendering"), ("video_qa", "video_qa"), ("metadata", "metadata"), ("playback_check", "staging")]]

STAGES += [
    ("bot_review", "SELECT jsonb_build_object('production_id', p.id) FROM productions p JOIN settings s ON s.key='review_bot' "
                   "WHERE p.status='awaiting_review' AND p.source='auto' AND p.updated_at <= now() - interval '5 minutes' AND (s.value->>'enabled')::boolean "
                   "AND (NOT EXISTS (SELECT 1 FROM bot_reviews br WHERE br.production_id=p.id AND br.render_sha256=("
                   "SELECT a.sha256 FROM artifacts a WHERE a.production_id=p.id AND a.kind='render' ORDER BY a.version DESC LIMIT 1)) "
                   f"OR {revise.REPAIR_CHANGED_NOTHING})")
]

STAGES += [
    ("schedule", "SELECT jsonb_build_object('production_id', p.id) FROM productions p WHERE p.status='approved' AND EXISTS ("
                 "SELECT 1 FROM platform_accounts pa WHERE pa.channel_id=p.channel_id AND pa.enabled "
                 "AND (p.format<>'long-16x9' OR p.source<>'auto' OR pa.platform IN ('youtube','dryrun')) AND NOT EXISTS ("
                 "SELECT 1 FROM publications pu WHERE pu.production_id=p.id AND pu.platform_account_id=pa.id))"),
    ("publish", "SELECT jsonb_build_object('publication_id', id) FROM publications WHERE status='scheduled' AND scheduled_for <= now()"),
    ("verify", "SELECT jsonb_build_object('publication_id', id) FROM publications WHERE status='processing'"),
    # Phase 7: a snapshot per published video per age bucket once that age is reached
    ("analytics", "SELECT jsonb_build_object('publication_id', pu.id, 'bucket', b.key) FROM publications pu "
                  "JOIN platform_accounts pa ON pa.id=pu.platform_account_id, settings s, jsonb_each_text(s.value->'buckets') b "
                  "WHERE s.key='analytics' AND pu.status='published' AND pa.platform <> 'dryrun' AND pa.removed_at IS NULL "
                  "AND pu.published_at + make_interval(days => b.value::int) <= now() "
                  "AND NOT EXISTS (SELECT 1 FROM metrics_snapshots ms WHERE ms.publication_id=pu.id AND ms.age_bucket=b.key) "
                  "AND NOT EXISTS (SELECT 1 FROM jobs j WHERE j.kind='analytics' AND j.payload->>'publication_id'=pu.id::text "
                  "    AND j.payload->>'bucket'=b.key AND j.created_at > now() - interval '6 hours')"),
    ("portfolio", "SELECT '{}'::jsonb WHERE NOT EXISTS (SELECT 1 FROM jobs WHERE kind='portfolio' AND created_at > now() - interval '24 hours')"),
    # Phase 9: Multi-signal Trend Radar + Educational Outlier Extractor on strict quota schedules
    ("trend_radar", "SELECT '{}'::jsonb FROM settings t WHERE t.key='trends' AND NOT EXISTS (SELECT 1 FROM jobs WHERE kind='trend_radar' "
                    "AND created_at > now() - make_interval(hours => coalesce((t.value->>'radar_interval_hours')::int, 4)))"),
    ("outlier_scan", "SELECT '{}'::jsonb FROM settings t WHERE t.key='trends' AND NOT EXISTS (SELECT 1 FROM jobs WHERE kind='outlier_scan' "
                     "AND created_at > now() - make_interval(hours => coalesce((t.value->>'outlier_interval_hours')::int, 12)))"),
    # Phase 8: watchdog every N minutes; daily and weekly reports at local time, once per period
    ("watchdog", "SELECT '{}'::jsonb FROM settings o WHERE o.key='ops' AND NOT EXISTS (SELECT 1 FROM jobs WHERE kind='watchdog' "
                 "AND created_at > now() - make_interval(mins => (o.value->>'watchdog_minutes')::int))"),
    ("report", "SELECT '{\"kind\": \"daily\"}'::jsonb FROM settings o WHERE o.key='ops' "
               "AND extract(hour FROM now() AT TIME ZONE (o.value->>'timezone')) >= (o.value->>'daily_report_hour')::int "
               "AND NOT EXISTS (SELECT 1 FROM reports WHERE kind='daily' AND period = to_char(now() AT TIME ZONE (o.value->>'timezone'), 'YYYY-MM-DD'))"),
    ("report", "SELECT '{\"kind\": \"weekly\"}'::jsonb FROM settings o WHERE o.key='ops' "
               "AND extract(isodow FROM now() AT TIME ZONE (o.value->>'timezone')) = (o.value->>'weekly_report_weekday')::int + 1 "
               "AND extract(hour FROM now() AT TIME ZONE (o.value->>'timezone')) >= (o.value->>'weekly_report_hour')::int "
               "AND NOT EXISTS (SELECT 1 FROM reports WHERE kind='weekly' AND period = to_char(now() AT TIME ZONE (o.value->>'timezone'), 'IYYY-\"W\"IW'))"),
]

# Phase 12: episodes on topics whose Short did well, Shorts cut from them, thumbnail tests. All read settings.content.long.
_EPISODE = ("FROM productions p JOIN publications pu ON pu.production_id=p.id JOIN platform_accounts pa ON pa.id=pu.platform_account_id, settings s "
            "WHERE s.key='content' AND p.format='long-16x9' AND p.source='auto' AND pa.platform='youtube' AND pu.status='published' ")
_CUT = "EXISTS (SELECT 1 FROM events e WHERE e.entity='production' AND e.entity_id=p.id AND e.action='clips_cut' AND e.detail->>'wave'='%s') "
STAGES += [
    ("start_production", "SELECT jsonb_build_object('channel_id', ch.id, 'format', 'long-16x9') FROM channels ch, settings s WHERE s.key='content' "
                         "AND ch.status='active' AND (s.value#>>'{long,enabled}')::boolean AND s.value#>'{long,channels}' ? ch.id "
                         # one episode in the works at a time: it holds the Mac for hours
                         "AND NOT EXISTS (SELECT 1 FROM jobs j WHERE j.kind='start_production' AND j.payload->>'format'='long-16x9' AND j.status IN ('queued','running')) "
                         "AND NOT EXISTS (SELECT 1 FROM productions p WHERE p.format='long-16x9' AND p.source='auto' "
                         "    AND p.status NOT IN ('published','rejected','failed','approved','scheduled','awaiting_review')) "
                         "AND (SELECT count(*) FROM productions p WHERE p.channel_id=ch.id AND p.format='long-16x9' AND p.source='auto' AND p.status NOT IN ('failed','rejected') "
                         "    AND p.created_at > now() - interval '7 days') < (s.value#>>'{long,per_week}')::int "
                         f"AND EXISTS (SELECT 1 {longform.PROVEN} AND p.channel_id=ch.id AND ms.score >= (s.value#>>'{{long,min_topic_audience_score}}')::numeric) ORDER BY ch.id LIMIT 1"),
    ("clips", "SELECT DISTINCT jsonb_build_object('production_id', p.id, 'wave', 1) " + _EPISODE + "AND (s.value#>>'{long,clips}')::boolean AND NOT " + _CUT % 1),
    ("clips", "SELECT DISTINCT jsonb_build_object('production_id', p.id, 'wave', 2) " + _EPISODE + "AND (s.value#>>'{long,clips}')::boolean AND " + _CUT % 1 + "AND NOT " + _CUT % 2 +
              "AND EXISTS (SELECT 1 FROM metrics_snapshots ms WHERE ms.publication_id=pu.id AND ms.age_bucket='7d' AND ms.metrics ? 'retention')"),
    ("package_test", "SELECT jsonb_build_object('publication_id', pu.id) " + _EPISODE + "AND (s.value#>>'{long,package_test}')::boolean AND pu.detail->>'thumbnail'='set' "
                     "AND NOT EXISTS (SELECT 1 FROM package_tests pt WHERE pt.publication_id=pu.id AND pt.outcome IS NOT NULL) "
                     # a thumbnail the owner chose themselves stays
                     "AND (SELECT a.meta ? 'archetype' FROM artifacts a WHERE a.production_id=p.id AND a.kind='thumbnail' ORDER BY a.version DESC LIMIT 1) "
                     "AND (EXISTS (SELECT 1 FROM package_tests pt WHERE pt.publication_id=pu.id) OR pu.published_at > now() - interval '2 days') "
                     "AND NOT EXISTS (SELECT 1 FROM jobs j WHERE j.kind='package_test' AND j.payload->>'publication_id'=pu.id::text AND j.created_at > now() - interval '20 hours')"),
]

# Deterministic checks give the same answer on retry; don't burn CPU repeating them.
MAX_ATTEMPTS = {"style_reference": 1, "video_qa": 1, "render": 2, "bot_review": 3, "ingest": 2, "trend_radar": 2, "outlier_scan": 2}

PRIORITY = {"style_reference": 120, "watchdog": 1, "report": 3, "analytics": 160, "portfolio": 170, "trend_radar": 145, "outlier_scan": 155, "package_test": 165, "clips": 95, "publish": 5, "verify": 6, "schedule": 7, "playback_check": 10, "bot_review": 12, "metadata": 20, "video_qa": 30, "ingest": 36, "transcribe": 35, "detect": 34, "curated_storyboard": 33, "render": 40, "animate": 42, "assets": 45, "subtitles": 50, "tts": 60, "storyboard": 70, "script": 80, "start_production": 90, "topic_qa": 150, "research": 200}


JOB_TIMEOUT_S = {"style_reference": 1800, "ingest": 2400, "render": 3600, "publish": 3600}   # a 10 minute upload takes longer than the 30 minute default allows


# Self-healing: a dead production stage is reworked from the earliest stage that can change its outcome
# (a QA failure needs new input, not the same check again). After MAX_REWORKS the production is failed,
# which frees its in-flight slot so a stuck video can never stall a channel.
STAGE_STATUS = {"script": "scripting", "storyboard": "storyboard", "tts": "tts", "subtitles": "subtitles", "assets": "assets",
                "animate": "animating", "render": "rendering", "video_qa": "video_qa", "metadata": "metadata", "playback_check": "staging"}
REWORK = {"script": "scripting", "storyboard": "storyboard", "tts": "tts", "subtitles": "tts", "assets": "storyboard",
          "animate": "animating", "render": "assets", "video_qa": "tts", "metadata": "metadata", "playback_check": "staging"}
MAX_REWORKS, HEAL_AFTER_MIN = 3, 10


def rework_target(kind, reworks, error=""):
    """Where a production goes after its `kind` stage dead-lettered, given how many reworks it already had."""
    if reworks >= MAX_REWORKS:
        return "failed"
    if kind == "video_qa" and ("no_black_frames" in error or "no_frozen_frames" in error):
        return "storyboard"  # bad frames come from the footage, so new narration would not change them
    return REWORK[kind]


def heal(c):
    rows = c.execute(
        "SELECT DISTINCT ON (p.id) j.id, j.kind, p.id, left(j.error, 300), (SELECT count(*) FROM events e WHERE e.entity='production' "
        "  AND e.entity_id=p.id AND e.action='auto_rework') "
        "FROM jobs j JOIN productions p ON p.id = j.payload->>'production_id' "
        "WHERE j.status='dead' AND p.source='auto' AND j.kind = ANY(%s) AND p.status = (%s::jsonb)->>j.kind "
        "AND coalesce(j.finished_at, j.heartbeat_at, j.created_at) < now() - make_interval(mins => %s) "  # reaper sets no finished_at
        "ORDER BY p.id, j.id DESC",
        (list(STAGE_STATUS), Jsonb(STAGE_STATUS), HEAL_AFTER_MIN)).fetchall()
    for jid, kind, pid, error, n in rows:
        target = rework_target(kind, n, error or "")
        c.execute("UPDATE jobs SET status='failed' WHERE status='dead' AND kind=%s AND payload->>'production_id'=%s", (kind, pid))  # unblocks the feeder
        c.execute("UPDATE productions SET status=%s, updated_at=now() WHERE id=%s", (target, pid))
        if kind == "render":  # whoever drew it failed: fetch footage and draw it the plain way here
            c.execute("UPDATE productions p SET visuals='stock' WHERE p.id=%s AND p.visuals IS DISTINCT FROM 'stock' "
                      "AND NOT (p.visuals='blender' AND " + WAITS + ")", (pid,))
        detail = {"job_id": jid, "stage": kind, "to": target, "rework": n + 1, "error": error}
        event(c, "feeder", "production", pid, "auto_rework" if target != "failed" else "auto_failed", detail)
        log.info("healer %s %s", pid, detail)
        if target == "failed":
            telegram(f"FPHouse: {pid} failed for good after {n} reworks at {kind}.\n{error}")
    return rows


# Last resort when healing keeps failing: a channel with RESET_AFTER_FAILS productions failed for good within
# RESET_WINDOW_H and nothing reaching review in that time clears its in-flight pipeline, so start_production
# refills it with fresh topics. At most once per window per channel; productions with a running job are left alone.
RESET_AFTER_FAILS, RESET_WINDOW_H = 3, 12
IN_FLIGHT_DONE = ("published", "rejected", "failed", "approved", "scheduled", "awaiting_review")


def should_reset(fails, reviewed, recent_reset):
    return fails >= RESET_AFTER_FAILS and reviewed == 0 and not recent_reset


def reset_channel(c, ch, reason):
    """Fail every in-flight production of a channel (except ones mid-job) and clear their waiting jobs."""
    pids = [r[0] for r in c.execute(
        "SELECT p.id FROM productions p WHERE p.channel_id=%s AND p.source='auto' AND p.status <> ALL(%s) AND NOT EXISTS ("
        "SELECT 1 FROM jobs j WHERE j.payload->>'production_id'=p.id AND j.status='running')", (ch, list(IN_FLIGHT_DONE))).fetchall()]
    if pids:
        c.execute("UPDATE jobs SET status='failed', error=coalesce(error, 'pipeline reset') "
                  "WHERE status IN ('queued','dead') AND payload->>'production_id' = ANY(%s)", (pids,))
        c.execute("UPDATE productions SET status='failed', updated_at=now() WHERE id = ANY(%s)", (pids,))
        for pid in pids:
            event(c, "feeder", "production", pid, "pipeline_reset", {"reason": reason})
    event(c, "feeder", "channel", ch, "pipeline_reset", {"reason": reason, "productions": pids})
    log.warning("pipeline reset %s: %s (%d productions)", ch, reason, len(pids))
    telegram(f"FPHouse: {ch} pipeline reset ({reason}). {len(pids)} in-flight productions cleared; starting fresh topics.")
    return pids


def reset_stalled(c):
    rows = c.execute(
        "SELECT ch.id, "
        " (SELECT count(*) FROM events e JOIN productions p ON p.id=e.entity_id WHERE e.entity='production' AND e.action='auto_failed' "
        "   AND p.channel_id=ch.id AND e.at > now() - make_interval(hours => %s)), "
        " (SELECT count(*) FROM events e JOIN productions p ON p.id=e.entity_id WHERE e.entity='production' AND e.action='awaiting_review' "
        "   AND p.source='auto' AND p.channel_id=ch.id AND e.at > now() - make_interval(hours => %s)), "
        " EXISTS (SELECT 1 FROM events e WHERE e.entity='channel' AND e.entity_id=ch.id AND e.action='pipeline_reset' "
        "   AND e.at > now() - make_interval(hours => %s)) "
        "FROM channels ch WHERE ch.status='active'", (RESET_WINDOW_H,) * 3).fetchall()
    for ch, fails, reviewed, recent in rows:
        if should_reset(fails, reviewed, recent):
            reset_channel(c, ch, f"{fails} productions failed after self-heal in {RESET_WINDOW_H} h, none reached review")


# Dead jobs outside the production stages that are safe to repeat are released after a cool-off, so an outage
# (LLM down, sign-in expired, no network) fixes itself once the cause is gone. A publish is repeated only when it never started.
REVIVE_AFTER_H = 6
NEVER_UPLOADED = ["NotConfigured%", "%Temporary failure in name resolution%", "%Network is unreachable%", "HTTPError: HTTP Error 401%"]


def revive(c):
    c.execute("UPDATE jobs SET status='failed' WHERE status='dead' AND coalesce(finished_at, heartbeat_at, created_at) < now() - make_interval(hours => %s) "
              "AND (kind IN ('analytics','bot_review','verify','clips','package_test') OR (kind='publish' AND error LIKE ANY(%s) AND payload->>'publication_id' IN ("
              "SELECT pu.id::text FROM publications pu JOIN platform_accounts pa ON pa.id=pu.platform_account_id WHERE pa.platform='youtube')))", (REVIVE_AFTER_H, NEVER_UPLOADED))


def feed_once():
    queued = []
    with pool.connection() as c:
        revive(c)
        release_from_mac(c)
        heal(c)
        reset_stalled(c)
        for kind, sql in STAGES:
            if kind not in ENABLED | set(MAC_KINDS):
                continue  # stage not enabled on this worker
            for (payload,) in c.execute(sql).fetchall():
                # A dead production stage is not re-queued as is; heal() reworks or fails it.
                busy = c.execute("SELECT 1 FROM jobs WHERE kind=%s AND payload=%s AND (status IN ('queued','running') "
                                 "OR (status='dead' AND (payload ? 'production_id' OR payload ? 'publication_id')))", (kind, Jsonb(payload))).fetchone()
                if not busy:
                    attempts, limit = MAX_ATTEMPTS.get(kind, 3), JOB_TIMEOUT_S.get(kind, 1800)
                    if kind == "render" and c.execute("SELECT format='long-16x9' FROM productions WHERE id=%s", (payload["production_id"],)).fetchone()[0]:
                        attempts, limit = 4, 6 * 3600   # finished chapters are kept, so each try goes on where the last one stopped
                    if kind == "script" and c.execute("SELECT format='long-16x9' FROM productions WHERE id=%s", (payload["production_id"],)).fetchone()[0]:
                        limit = 2 * 3600   # one model call per chapter, each tried up to three times
                    jid = c.execute("INSERT INTO jobs (kind, payload, priority, max_attempts, timeout_s) VALUES (%s,%s,%s,%s,%s) RETURNING id",
                                    (kind, Jsonb(payload), PRIORITY.get(kind, 200), attempts, limit)).fetchone()[0]
                    event(c, "feeder", "job", jid, "create", {"kind": kind, "payload": payload})
                    queued.append((kind, payload))
    return queued


def feeder(stop):
    scan = None
    while not stop.is_set():
        interval = 300
        try:
            with pool.connection() as c:
                interval = int(c.execute("SELECT value->>'feeder_interval_s' FROM settings WHERE key='pipeline'").fetchone()[0])
            interval = min(interval, 60)  # Keep the five-minute review delay accurate.
            for kind, payload in feed_once():
                log.info("feeder queued %s %s", kind, payload)
        except Exception:
            log.exception("feeder error")
        try:
            with pool.connection() as c:
                stats.sample(c)
        except Exception:
            log.exception("stats sample error")
        if not (scan and scan.is_alive()):  # the curated NAS inbox, off-thread so a slow share can't stall the feeder
            scan = threading.Thread(target=curated.tick, daemon=True)
            scan.start()
        stop.wait(interval)


# ---------- API ----------

app = FastAPI(title="fphouse-worker")
stop = threading.Event()


@app.on_event("startup")
def startup():
    pool.open(wait=True, timeout=60)
    migrate()
    with pool.connection() as c:  # forget runner rows from older WORKER_KINDS layouts (keeps the office floor honest)
        names = [f"{HOST}-{k.replace('+', '-')}-{i}" for k, n in KINDS.items() for i in range(n)]
        c.execute("DELETE FROM workers WHERE host=%s AND name <> ALL(%s) AND kind <> 'archive'", (HOST, names))
    unknown = ENABLED - set(handlers.REGISTRY)
    if unknown:
        raise RuntimeError(f"WORKER_KINDS names unknown job kinds {sorted(unknown)}")
    for kind, n in KINDS.items():
        for i in range(n):
            threading.Thread(target=runner, args=(f"{HOST}-{kind.replace('+', '-')}-{i}", kind, stop), daemon=True).start()
    threading.Thread(target=reaper, args=(stop,), daemon=True).start()
    threading.Thread(target=feeder, args=(stop,), daemon=True).start()


@app.on_event("shutdown")
def shutdown():
    stop.set()


def auth(authorization: str = Header(default="")):
    if not hmac.compare_digest(authorization.encode(), f"Bearer {TOKEN}".encode()):
        raise HTTPException(401, "missing or wrong bearer token")


class JobIn(BaseModel):
    kind: str
    payload: dict = Field(default_factory=dict)
    priority: int = 100
    max_attempts: int = Field(3, ge=1, le=10)
    timeout_s: int = Field(1800, ge=1, le=6 * 3600)
    production_id: str | None = None
    idempotency_key: str | None = None


JOB_COLS = "id, kind, status, priority, attempts, max_attempts, timeout_s, worker, error, result, payload, production_id, created_at, started_at, finished_at"


def job_dict(row):
    return dict(zip([s.strip() for s in JOB_COLS.split(",")], row))


@app.get("/health")
def health():
    with pool.connection() as c:
        c.execute("SELECT 1")
    return {"ok": True, "kinds": KINDS}


app.include_router(remote.router(pool, auth, claim, finish, set_worker, mac_renders, cli_subs_on))


class MacRender(BaseModel):
    enabled: bool
    actor: str = Field(min_length=1, max_length=100)


def mac_state(c):
    online, busy = c.execute("SELECT count(*) > 0, count(current_job) > 0 FROM workers WHERE host<>%s AND kind<>'archive' "
                             "AND heartbeat_at > now() - interval '1 minute'", (HOST,)).fetchone()
    return {"enabled": mac_renders(c), "online": online, "busy": busy}


@app.get("/mac-render", dependencies=[Depends(auth)])
def mac_render():
    with pool.connection() as c:
        return mac_state(c)


@app.post("/mac-render", dependencies=[Depends(auth)])
def set_mac_render(b: MacRender):
    with pool.connection() as c:
        c.execute("INSERT INTO settings (key, value) VALUES ('mac_render', %s) ON CONFLICT (key) DO UPDATE SET value=EXCLUDED.value, "
                  "updated_at=now()", (Jsonb({"enabled": b.enabled}),))
        curated.event(c, b.actor, "settings", "mac_render", "mac_render_on" if b.enabled else "mac_render_off")
        if not b.enabled:
            # Disconnect now: hand the Mac's running jobs back (its next heartbeat is refused and it stops). Its row stays,
            # marked switched off by an epoch heartbeat, so the office keeps its room and the watchdog does not call it dead.
            c.execute("UPDATE jobs SET status='queued', worker=NULL, attempts=greatest(attempts-1, 0), run_after=now() "
                      "WHERE status='running' AND worker IN (SELECT name FROM workers WHERE host<>%s)", (HOST,))
            c.execute("UPDATE workers SET state='idle', current_job=NULL, heartbeat_at='epoch' WHERE host<>%s AND kind<>'archive'", (HOST,))
        return mac_state(c)


@app.get("/cli-subs", dependencies=[Depends(auth)])
def get_cli_subs():
    with pool.connection() as c:
        return {"enabled": cli_subs_on(c)}


@app.post("/cli-subs", dependencies=[Depends(auth)])
def set_cli_subs(b: MacRender):
    with pool.connection() as c:
        c.execute("INSERT INTO settings (key, value) VALUES ('cli_subs', %s) ON CONFLICT (key) DO UPDATE SET value=EXCLUDED.value, "
                  "updated_at=now()", (Jsonb({"enabled": b.enabled}),))
        curated.event(c, b.actor, "settings", "cli_subs", "cli_subs_on" if b.enabled else "cli_subs_off")
        if not b.enabled:
            c.execute("UPDATE jobs SET status='queued', worker=NULL, attempts=greatest(attempts-1, 0), run_after=now() "
                      "WHERE status='running' AND worker IN (SELECT name FROM workers WHERE host<>%s)", (HOST,))
            c.execute("UPDATE workers SET state='idle', current_job=NULL, heartbeat_at='epoch' WHERE host<>%s AND kind<>'archive'", (HOST,))
        return {"enabled": cli_subs_on(c)}
app.include_router(curated_api.router(pool, auth))
app.include_router(styles_api.router(pool, auth, lambda j: create_job(j), lambda **k: JobIn(**k)))
app.include_router(trends_api.router(pool, auth, lambda j: create_job(j), lambda **k: JobIn(**k)))


class ReviewIn(BaseModel):
    decision: str = Field(pattern="^(approve|revise|reject)$")
    reasons: list[str] = Field(default_factory=list)
    notes: str | None = Field(None, max_length=2000)
    reviewer: str = Field(min_length=1, max_length=100)
    user_id: int | None = None   # set by the dashboard from the login session; the browser can't choose it
    publish_at: datetime | None = None   # optional per-video publish time (approve only); must be timezone-aware


class ManualReviewIn(BaseModel):
    actor: str = Field(min_length=1, max_length=100)


class ThumbIn(BaseModel):
    at_s: float = Field(ge=0, le=3600)   # a time in the finished video
    actor: str = Field(min_length=1, max_length=100)


class ReviewBotIn(BaseModel):
    enabled: bool


# ---------- accounts (dashboard server only; browsers never call these) ----------

import auth as authlib


class LoginIn(BaseModel):
    username: str = Field(max_length=64)
    password: str = Field(max_length=256)
    ip: str = Field("", max_length=64)
    user_agent: str = Field("", max_length=300)


class TokenIn(BaseModel):
    token: str = Field(min_length=20, max_length=200)


class PasswordIn(TokenIn):
    current: str = Field(max_length=256)
    new: str = Field(max_length=256)


class UserIn(BaseModel):
    username: str = Field(pattern="^[a-z0-9._-]{3,32}$")
    role: str = Field(pattern="^(admin|reviewer)$")


class UserPatch(BaseModel):
    role: str | None = Field(None, pattern="^(admin|reviewer)$")
    active: bool | None = None
    reset_password: bool = False


@app.post("/auth/login", dependencies=[Depends(auth)])
def auth_login(b: LoginIn):
    with pool.connection() as c:
        try:
            token, user = authlib.login(c, b.username, b.password, b.ip, b.user_agent)
        except ValueError as e:
            c.commit()  # keep the failed attempt for rate limiting
            raise HTTPException(429 if "Too many" in str(e) else 401, str(e))
        event(c, user["username"], "user", user["id"], "login", {"ip": b.ip})
    return {"token": token, "user": user, "max_age": authlib.SESSION_DAYS * 86400}


@app.post("/auth/session", dependencies=[Depends(auth)])
def auth_session(b: TokenIn):
    with pool.connection() as c:
        u = authlib.session_user(c, b.token)
    if not u:
        raise HTTPException(401, "not signed in")
    return u


@app.post("/auth/logout", dependencies=[Depends(auth)])
def auth_logout(b: TokenIn):
    with pool.connection() as c:
        c.execute("DELETE FROM sessions WHERE token_hash=%s", (authlib.token_hash(b.token),))
    return {"ok": True}


@app.post("/auth/password", dependencies=[Depends(auth)])
def auth_password(b: PasswordIn):
    problem = authlib.password_problem(b.new)
    if problem:
        raise HTTPException(422, problem)
    with pool.connection() as c:
        u = authlib.session_user(c, b.token)
        if not u:
            raise HTTPException(401, "not signed in")
        stored = c.execute("SELECT password_hash FROM users WHERE id=%s", (u["id"],)).fetchone()[0]
        if not authlib.verify_password(b.current, stored):
            raise HTTPException(403, "Your current password is wrong.")
        c.execute("UPDATE users SET password_hash=%s, must_change=false WHERE id=%s", (authlib.hash_password(b.new), u["id"]))
        # sign out every other session of this user
        c.execute("DELETE FROM sessions WHERE user_id=%s AND token_hash<>%s", (u["id"], authlib.token_hash(b.token)))
        event(c, u["username"], "user", u["id"], "password_changed")
    return {"ok": True}


@app.get("/users", dependencies=[Depends(auth)])
def users_list():
    with pool.connection() as c:
        rows = c.execute("SELECT id, username, role, active, must_change, created_at, last_login FROM users ORDER BY username").fetchall()
    return [dict(zip(["id", "username", "role", "active", "must_change", "created_at", "last_login"], r)) for r in rows]


@app.post("/users", dependencies=[Depends(auth)], status_code=201)
def users_create(b: UserIn, actor: str = "admin"):
    pw = authlib.temp_password()
    with pool.connection() as c:
        if c.execute("SELECT 1 FROM users WHERE username=%s", (b.username,)).fetchone():
            raise HTTPException(409, "That username is taken.")
        uid = c.execute("INSERT INTO users (username, password_hash, role) VALUES (%s,%s,%s) RETURNING id",
                        (b.username, authlib.hash_password(pw), b.role)).fetchone()[0]
        event(c, actor, "user", uid, "user_created", {"role": b.role})
    return {"id": uid, "username": b.username, "role": b.role, "temporary_password": pw}


@app.patch("/users/{uid}", dependencies=[Depends(auth)])
def users_update(uid: int, b: UserPatch, actor: str = "admin"):
    with pool.connection() as c:
        row = c.execute("SELECT username, role FROM users WHERE id=%s", (uid,)).fetchone()
        if not row:
            raise HTTPException(404, "no such user")
        admins = c.execute("SELECT count(*) FROM users WHERE role='admin' AND active").fetchone()[0]
        if row[1] == "admin" and admins <= 1 and (b.role == "reviewer" or b.active is False):
            raise HTTPException(409, "Keep at least one active admin.")
        out = {"id": uid}
        if b.role:
            c.execute("UPDATE users SET role=%s WHERE id=%s", (b.role, uid))
        if b.active is not None:
            c.execute("UPDATE users SET active=%s WHERE id=%s", (b.active, uid))
            if not b.active:
                c.execute("DELETE FROM sessions WHERE user_id=%s", (uid,))
        if b.reset_password:
            pw = authlib.temp_password()
            c.execute("UPDATE users SET password_hash=%s, must_change=true WHERE id=%s", (authlib.hash_password(pw), uid))
            c.execute("DELETE FROM sessions WHERE user_id=%s", (uid,))
            out["temporary_password"] = pw
        event(c, actor, "user", uid, "user_updated", {"role": b.role, "active": b.active, "reset": b.reset_password})
    return out


# ---------- publishing accounts (Accounts page) ----------
import accounts as acc


class AccountIn(BaseModel):
    channel_id: str = Field(max_length=16)
    platform: str = Field(max_length=16)
    label: str | None = Field(default=None, max_length=60)


class AccountPatch(BaseModel):
    enabled: bool | None = None
    privacy: str | None = None
    label: str | None = Field(default=None, max_length=60)


class AppKeysIn(BaseModel):
    client_id: str = Field(min_length=4, max_length=300)
    client_secret: str = Field(min_length=4, max_length=300)


class OAuthIn(BaseModel):
    state: str = Field(max_length=100)
    code: str = Field(max_length=2000)


def _acc(fn, *a, **k):
    try:
        with pool.connection() as c:
            return fn(c, *a, **k)
    except LookupError as e:
        raise HTTPException(404, str(e))
    except ValueError as e:
        raise HTTPException(400, str(e))


@app.get("/accounts", dependencies=[Depends(auth)])
def accounts_list():
    return _acc(acc.overview)


@app.post("/accounts", dependencies=[Depends(auth)], status_code=201)
def accounts_add(b: AccountIn, actor: str = "admin"):
    def go(c):
        if b.label and c.execute("SELECT 1 FROM platform_accounts WHERE platform=%s AND lower(label)=lower(%s) AND channel_id<>%s AND removed_at IS NULL",
                                 (b.platform, b.label.strip(), b.channel_id)).fetchone():
            raise ValueError("That account already belongs to another niche.")
        aid = acc.add(c, b.channel_id, b.platform, b.label)
        event(c, actor, "platform_account", aid, "account_added", {"channel": b.channel_id, "platform": b.platform})
        return {"id": aid}
    return _acc(go)


@app.patch("/accounts/{aid}", dependencies=[Depends(auth)])
def accounts_update(aid: int, b: AccountPatch, actor: str = "admin"):
    def go(c):
        if b.enabled and c.execute("SELECT 1 FROM platform_accounts a JOIN platform_accounts o ON o.platform=a.platform AND o.external_id=a.external_id "
                                   "AND o.channel_id<>a.channel_id WHERE a.id=%s AND o.enabled", (aid,)).fetchone():
            raise ValueError("The same account is publishing for another niche. Turn it off there first.")
        acc.update(c, aid, b.enabled, b.privacy, b.label)
        event(c, actor, "platform_account", aid, "account_updated", b.model_dump(exclude_none=True))
        return {"ok": True}
    return _acc(go)


@app.delete("/accounts/{aid}", dependencies=[Depends(auth)])
def accounts_remove(aid: int, actor: str = "admin"):
    def go(c):
        acc.remove(c, aid)
        event(c, actor, "platform_account", aid, "account_removed")
        return {"ok": True}
    return _acc(go)


@app.put("/accounts/apps/{platform}", dependencies=[Depends(auth)])
def accounts_app_keys(platform: str, b: AppKeysIn, actor: str = "admin"):
    def go(c):
        acc.save_app_keys(platform, b.client_id, b.client_secret)
        event(c, actor, "platform_app", platform, "app_keys_saved")
        return {"ok": True}
    return _acc(go)


@app.post("/accounts/{aid}/connect", dependencies=[Depends(auth)])
def accounts_connect(aid: int):
    return {"url": _acc(acc.start_connect, aid)}


@app.post("/accounts/oauth/callback", dependencies=[Depends(auth)])
def accounts_callback(b: OAuthIn, actor: str = "admin"):
    def go(c):
        out = acc.finish_connect(c, b.state, b.code)
        event(c, actor, "platform_account", out["id"], "account_connected", {"title": out["title"]})
        return out
    try:
        return _acc(go)
    except HTTPException:
        raise
    except Exception as e:                      # network/token errors from the platform: say so, keep the worker up
        raise HTTPException(502, f"The platform refused the sign-in: {str(e)[:200]}")


STAGE_ORDER = ["scripting", "storyboard", "tts", "subtitles", "assets", "animating", "rendering"]


# ---------- revisions (bin/fph) ----------

class ReviseIn(BaseModel):
    instruction: str = Field(min_length=1, max_length=2000)
    plan: dict
    check_only: bool = False


class RevertIn(BaseModel):
    version: int = Field(ge=1)


def _revising(fn, pid=None):
    import revise
    if pid and curated_stages.source_of(pid) not in (None, "auto"):
        raise HTTPException(409, "curated videos are revised from the review page")
    try:
        with pool.connection() as c:
            return fn(revise, c)
    except revise.Refused as e:
        raise HTTPException(409, str(e))


@app.get("/projects/{pid}", dependencies=[Depends(auth)])
def project(pid: str):
    return _revising(lambda revise, c: revise.state(c, pid))


@app.post("/projects/{pid}/revise", dependencies=[Depends(auth)])
def project_revise(pid: str, b: ReviseIn):
    def run(revise, c):
        if not b.check_only:
            return revise.apply(c, pid, b.instruction, b.plan)
        revise._locked(c, pid)
        first = revise.check_plan(b.plan)
        revise._new_board(c, pid, b.plan, first)  # writes nothing
        return {"restarts_at": first}
    return _revising(run, pid)


@app.post("/projects/{pid}/revert", dependencies=[Depends(auth)])
def project_revert(pid: str, b: RevertIn):
    return _revising(lambda revise, c: revise.revert(c, pid, b.version), pid)


@app.get("/review-bot", dependencies=[Depends(auth)])
def review_bot_settings():
    with pool.connection() as c:
        row = c.execute("SELECT value FROM settings WHERE key='review_bot'").fetchone()
    if not row:
        raise HTTPException(500, "review bot setting is missing")
    return {"enabled": bool(row[0].get("enabled"))}


@app.put("/review-bot", dependencies=[Depends(auth)])
def update_review_bot(b: ReviewBotIn, actor: str = "admin"):
    with pool.connection() as c:
        row = c.execute("UPDATE settings SET value=%s, updated_at=now() WHERE key='review_bot' RETURNING value",
                        (Jsonb({"enabled": b.enabled}),)).fetchone()
        if not row:
            raise HTTPException(500, "review bot setting is missing")
        event(c, actor, "settings", "review_bot", "review_bot_toggled", {"enabled": b.enabled})
    return {"enabled": bool(row[0].get("enabled"))}


@app.post("/productions/{pid}/manual-review", dependencies=[Depends(auth)])
def reopen_for_manual_review(pid: str, r: ManualReviewIn):
    with pool.connection() as c:
        row = c.execute(
            "UPDATE productions p SET status='awaiting_review', updated_at=now() WHERE p.id=%s AND p.status='rejected' "
            "AND EXISTS (SELECT 1 FROM bot_reviews br WHERE br.production_id=p.id AND br.decision='reject') RETURNING p.id",
            (pid,),
        ).fetchone()
        if not row:
            exists = c.execute("SELECT 1 FROM productions WHERE id=%s", (pid,)).fetchone()
            if not exists:
                raise HTTPException(404, "no such production")
            raise HTTPException(409, "only bot-rejected videos can be reopened for manual review")
        event(c, r.actor, "production", pid, "manual_review_reopened")
    return {"production_id": pid, "status": "awaiting_review"}


@app.get("/productions/{pid}/frames", dependencies=[Depends(auth)])
def thumbnail_frames(pid: str, n: int = 6):
    import render
    with pool.connection() as c:
        row = c.execute("SELECT status FROM productions WHERE id=%s", (pid,)).fetchone()
        if not row:
            raise HTTPException(404, "no such production")
        if row[0] != "awaiting_review":
            raise HTTPException(409, "the thumbnail can be changed while the video waits for review")
        return {"frames": render.frame_candidates(c, pid, max(2, min(n, 12)))}


@app.put("/productions/{pid}/thumbnail-upload", dependencies=[Depends(auth)])
async def upload_thumbnail(pid: str, actor: str, request: Request):
    import render
    if int(request.headers.get("content-length") or 0) > 2 * 1024 * 1024 + 1024:
        raise HTTPException(413, "the picture is over 2 MB")
    data = await request.body()
    with pool.connection() as c:
        row = c.execute("SELECT status FROM productions WHERE id=%s FOR UPDATE", (pid,)).fetchone()
        if not row:
            raise HTTPException(404, "no such production")
        if row[0] != "awaiting_review":
            raise HTTPException(409, "the thumbnail can be changed while the video waits for review")
        try:
            version = render.save_custom_thumbnail(c, pid, data)
        except ValueError as e:
            raise HTTPException(422, str(e))
        event(c, actor[:100], "production", pid, "thumbnail_uploaded", {"bytes": len(data)})
    return {"production_id": pid, "version": version}


@app.get("/productions/{pid}/preflight", dependencies=[Depends(auth)])
def preflight(pid: str, at: datetime | None = None):
    import publishing
    if at is not None and at.tzinfo is None:
        raise HTTPException(422, "at needs a time zone")
    with pool.connection() as c:
        out = publishing.preflight(c, pid, at)
    if out is None:
        raise HTTPException(404, "no such production")
    return out


@app.post("/productions/{pid}/thumbnail", dependencies=[Depends(auth)])
def pick_thumbnail(pid: str, b: ThumbIn):
    """Use the frame at a chosen time as the thumbnail. Saved as a new version bound to the current render, so publishing picks it up."""
    import render
    with pool.connection() as c:
        row = c.execute("SELECT status, format FROM productions WHERE id=%s FOR UPDATE", (pid,)).fetchone()
        if not row:
            raise HTTPException(404, "no such production")
        if row[0] != "awaiting_review":
            raise HTTPException(409, "the thumbnail can be changed while the video waits for review")
        before = c.execute("SELECT count(*) FROM artifacts WHERE production_id=%s AND kind='thumbnail'", (pid,)).fetchone()[0]
        render.thumbnail(c, pid, b.at_s, 1280 if row[1] == render.LONG else 720)  # logs and returns on failure
        if c.execute("SELECT count(*) FROM artifacts WHERE production_id=%s AND kind='thumbnail'", (pid,)).fetchone()[0] == before:
            raise HTTPException(422, "no frame at that time; pick a time inside the video")
        event(c, b.actor, "production", pid, "thumbnail_picked", {"at_s": round(b.at_s, 2)})
    return {"production_id": pid, "at_s": round(b.at_s, 2)}


@app.post("/productions/{pid}/review", dependencies=[Depends(auth)])
def review(pid: str, r: ReviewIn):
    """Record a human decision; it shapes the next scripts, templates, hooks and topics (learning.py)."""
    notification = None
    with pool.connection() as c:
        tags = c.execute("SELECT value->'tags' FROM settings WHERE key='feedback'").fetchone()[0]
        bad = [t for t in r.reasons if t not in tags]
        if bad:
            raise HTTPException(422, f"unknown reasons {bad}; known: {sorted(tags)}")
        if not (r.reasons or r.notes):
            raise HTTPException(422, "say why: give at least one reason or a comment")
        positive = [t for t in r.reasons if tags[t].get("positive")]
        if r.decision != "approve" and positive and len(positive) == len(r.reasons) and not r.notes:
            raise HTTPException(422, "a revise/reject needs at least one 'what's wrong' reason or a comment")
        row = c.execute(
            "SELECT p.channel_id, p.status, p.template, p.hook_type, p.topic_id, p.persona, p.voice_speed, ch.name, t.title, p.style, p.source, p.formula_id "
            "FROM productions p JOIN channels ch ON ch.id=p.channel_id JOIN topics t ON t.id=p.topic_id WHERE p.id=%s",
            (pid,),
        ).fetchone()
        if not row:
            raise HTTPException(404, "no such production")
        ch, status, template, hook, topic_id, persona, speed, channel_name, topic, style, source, formula_id = row
        curated_item = source != "auto"
        if r.publish_at is not None:
            if r.decision != "approve" or r.publish_at.tzinfo is None:
                raise HTTPException(422, "publish_at needs an approval and a time zone")
            import publishing
            bad = publishing.slot_problems(datetime.now(timezone.utc), r.publish_at, publishing.taken_slots(c, ch))
            if bad:
                raise HTTPException(422, "publish time " + "; ".join(bad))
            c.execute("UPDATE productions SET publish_at=%s WHERE id=%s", (r.publish_at, pid))
        c.execute("INSERT INTO feedback (production_id, channel_id, decision, reasons, notes, reviewer, stage, template, hook_type, persona, voice_speed, user_id, style, formula_id) "
                  "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)", (pid, ch, r.decision, r.reasons, r.notes, r.reviewer, status, template, hook, persona, speed, r.user_id, style, formula_id))
        topic_problem = bool({"boring_topic", "wrong_niche"} & set(r.reasons))
        if r.decision == "reject" or (r.decision == "revise" and topic_problem and not curated_item):
            new = "rejected"
            if topic_problem:
                c.execute("UPDATE topics SET status='rejected' WHERE id=%s", (topic_id,))
        elif r.decision == "revise" and curated_item:
            if status != "awaiting_review":
                raise HTTPException(409, "revise a curated video once it is waiting for review")
            new = "storyboard"
            # A revised script video is drawn in Blender again, not with the choice stored at first render
            # (stock when the Mac was full or away). While the Mac is off or away it waits in the queue.
            if source == "script":
                c.execute("UPDATE productions SET visuals='blender' WHERE id=%s AND style IS NOT NULL "
                          "AND EXISTS (SELECT 1 FROM settings WHERE key='render' AND value->>'visuals'='blender')", (pid,))
        elif r.decision == "revise":
            stages = [tags[t]["stage"] for t in r.reasons if tags[t]["stage"]] or ["scripting"]
            new = min(stages, key=lambda s: STAGE_ORDER.index(s) if s in STAGE_ORDER else 0)
            if new == "assets" and status in STAGE_ORDER and STAGE_ORDER.index(status) < STAGE_ORDER.index("assets"):
                new = status  # visuals feedback before render: nothing to redo yet
            if new in ("tts", "subtitles", "assets") and status in ("awaiting_review", "approved"):
                pass  # re-runs that stage; downstream stages (render, QA, metadata) follow automatically
        else:
            new = "approved" if status == "awaiting_review" else status  # pre-render approval only records feedback
            if new == "approved":
                # Bind the approval to the exact files: if the render or metadata changes, the hash no longer matches.
                h = dict(c.execute("SELECT DISTINCT ON (kind) kind, sha256 FROM artifacts WHERE production_id=%s AND kind IN ('render','metadata') "
                                   "ORDER BY kind, version DESC", (pid,)).fetchall())
                if set(h) != {"render", "metadata"}:
                    raise HTTPException(409, "production has no render/metadata to approve")
                c.execute("INSERT INTO approvals (production_id, decision, reviewer, render_sha256, metadata_sha256, notes) VALUES (%s,'approve',%s,%s,%s,%s)",
                          (pid, r.reviewer, h["render"], h["metadata"], r.notes))
        c.execute("UPDATE productions SET status=%s, updated_at=now() WHERE id=%s", (new, pid))
        event(c, r.reviewer, "production", pid, f"review_{r.decision}", {"reasons": r.reasons, "from": status, "to": new})
        import learning
        qa_profile = None if curated_item else learning.calibrate(c, ch, r.reasons if r.decision != "approve" and template not in learning.NOT_A_SHORT else ())  # QA learns from this review
        if curated_item:
            event(c, r.reviewer, "production", pid, f"curated_{r.decision}", {**curated_stages.info(c, pid), "actor": r.reviewer})
        if status == "awaiting_review" and new in ("approved", "rejected"):
            decision = "approve" if new == "approved" else "reject"
            notification = (pid, channel_name, topic, decision, r.reviewer, r.reasons, r.notes)
    if notification:
        notify_review_decision(*notification)
    return {"production_id": pid, "decision": r.decision, "status": new, "qa_profile": qa_profile}


@app.get("/productions", dependencies=[Depends(auth)])
def productions(status: str | None = None, limit: int = 50):
    with pool.connection() as c:
        rows = c.execute(
            "SELECT p.id, p.channel_id, t.title, p.status, p.template, p.hook_type, p.updated_at, p.storage_path, "
            "(SELECT meta->>'text' FROM artifacts a WHERE a.production_id=p.id AND a.kind='script' ORDER BY version DESC LIMIT 1), "
            "(SELECT path FROM artifacts a WHERE a.production_id=p.id AND a.kind='render' ORDER BY version DESC LIMIT 1), p.source "
            "FROM productions p JOIN topics t ON t.id=p.topic_id WHERE (%s::text IS NULL OR p.status=%s) "
            "ORDER BY CASE WHEN p.status='rejected' THEN p.updated_at ELSE p.created_at END DESC, p.id DESC LIMIT %s",
            (status, status, min(limit, 200))).fetchall()
    fields = ["id", "channel_id", "topic", "status", "template", "hook_type", "updated_at", "storage_path", "script", "render_path", "source"]
    productions = []
    for row in rows:
        item = dict(zip(fields, row))
        storage_path, render_path = item.pop("storage_path"), item.pop("render_path")
        item["video"] = render_path[len(storage_path) + 1:] if storage_path and render_path and render_path.startswith(storage_path + "/") else None
        productions.append(item)
    return productions


@app.get("/published", dependencies=[Depends(auth)])
def published_videos(limit: int = 200):
    """Approved and posted productions with channel, destination, status, and latest available analytics."""
    with pool.connection() as c:
        rows = c.execute(
            "SELECT p.id, p.status, ch.id, ch.name, t.title, pu.id, pa.platform, pa.label, pu.status, "
            "pu.scheduled_for, pu.published_at, pu.url, pu.error, pu.detail->>'title', pu.detail->>'privacy', ap.reviewer, ap.decided_at, "
            "ms.age_bucket, ms.metrics, ms.score, ms.collected_at "
            "FROM productions p JOIN channels ch ON ch.id=p.channel_id JOIN topics t ON t.id=p.topic_id "
            "LEFT JOIN publications pu ON pu.production_id=p.id AND EXISTS ("
            "SELECT 1 FROM platform_accounts real_pa WHERE real_pa.id=pu.platform_account_id AND real_pa.platform<>'dryrun') "
            "LEFT JOIN platform_accounts pa ON pa.id=pu.platform_account_id "
            "LEFT JOIN LATERAL (SELECT a.reviewer, a.decided_at FROM approvals a WHERE a.production_id=p.id AND a.decision='approve' "
            "AND (pu.id IS NULL OR a.id=pu.approval_id) ORDER BY a.decided_at DESC LIMIT 1) ap ON true "
            "LEFT JOIN LATERAL (SELECT age_bucket, metrics, score, collected_at FROM metrics_snapshots "
            "WHERE publication_id=pu.id ORDER BY CASE age_bucket WHEN '28d' THEN 1 WHEN '7d' THEN 2 WHEN '48h' THEN 3 ELSE 4 END LIMIT 1) ms ON true "
            "WHERE p.status IN ('approved','scheduled','published') "
            "ORDER BY coalesce(pu.published_at, pu.scheduled_for, ap.decided_at, p.created_at) DESC, p.id "
            "LIMIT %s", (min(max(limit, 1), 500),)
        ).fetchall()
    fields = ["production_id", "production_status", "channel_id", "channel", "topic", "publication_id", "platform",
              "account", "publication_status", "scheduled_for", "published_at", "url", "error", "video_title", "privacy",
              "approved_by", "approved_at", "metrics_bucket", "metrics", "performance_score", "metrics_at"]
    return [dict(zip(fields, r)) for r in rows]


class PublicationPatch(BaseModel):
    scheduled_for: datetime | None = None
    cancel: bool = False
    actor: str = Field(default="admin", min_length=1, max_length=100)


@app.get("/schedule", dependencies=[Depends(auth)])
def schedule_view(days_back: int = 45, days_ahead: int = 90):
    """Calendar data: scheduled/published posts, approved unscheduled videos, and channel posting cadences."""
    import publishing
    with pool.connection() as c:
        pub_rows = c.execute(
            "SELECT p.id, p.status, ch.id, ch.name, t.title, pu.id, pa.platform, pa.label, pu.status, "
            "pu.scheduled_for, pu.published_at, pu.url, pu.error, pu.detail->>'title', pu.detail->>'privacy', ap.reviewer, ap.decided_at, "
            "ms.age_bucket, ms.metrics, ms.score, p.style, p.source "
            "FROM publications pu JOIN productions p ON p.id=pu.production_id JOIN channels ch ON ch.id=p.channel_id "
            "JOIN topics t ON t.id=p.topic_id JOIN platform_accounts pa ON pa.id=pu.platform_account_id "
            "LEFT JOIN approvals ap ON ap.id=pu.approval_id "
            "LEFT JOIN LATERAL (SELECT age_bucket, metrics, score FROM metrics_snapshots "
            "WHERE publication_id=pu.id ORDER BY CASE age_bucket WHEN '28d' THEN 1 WHEN '7d' THEN 2 WHEN '48h' THEN 3 ELSE 4 END LIMIT 1) ms ON true "
            "WHERE pa.platform<>'dryrun' AND pu.status<>'removed' "
            "AND coalesce(pu.published_at, pu.scheduled_for) >= now() - make_interval(days => %s) "
            "AND coalesce(pu.published_at, pu.scheduled_for) <= now() + make_interval(days => %s) "
            "ORDER BY coalesce(pu.scheduled_for, pu.published_at) ASC, pu.id ASC LIMIT 600",
            (min(max(days_back, 1), 180), min(max(days_ahead, 1), 180)),
        ).fetchall()
        unsched_rows = c.execute(
            "SELECT p.id, ch.id, ch.name, t.title, p.publish_at, p.style, p.source, ap.reviewer, ap.decided_at "
            "FROM productions p JOIN channels ch ON ch.id=p.channel_id JOIN topics t ON t.id=p.topic_id "
            "LEFT JOIN LATERAL (SELECT reviewer, decided_at FROM approvals WHERE production_id=p.id AND decision='approve' ORDER BY decided_at DESC LIMIT 1) ap ON true "
            "WHERE p.status='approved' AND NOT EXISTS ("
            "SELECT 1 FROM publications pu JOIN platform_accounts pa ON pa.id=pu.platform_account_id "
            "WHERE pu.production_id=p.id AND pa.platform<>'dryrun' AND pu.status<>'removed') "
            "ORDER BY coalesce(p.publish_at, ap.decided_at, p.updated_at) ASC LIMIT 100"
        ).fetchall()
        ch_rows = c.execute("SELECT id, name, status, daily_quota, strategy FROM channels ORDER BY id").fetchall()
        acc_rows = c.execute(
            "SELECT channel_id, platform, label, enabled FROM platform_accounts WHERE platform<>'dryrun' AND removed_at IS NULL ORDER BY id"
        ).fetchall()
        now = datetime.now(timezone.utc)
        channels = []
        for ch_id, name, status, quota, strat in ch_rows:
            strat = strat or {}
            tz = strat.get("timezone", "Asia/Manila")
            times = strat.get("publish_times", publishing.DEFAULT_PUBLISH_TIMES)
            taken = publishing.taken_slots(c, ch_id)
            try:
                nxt = publishing.next_slot(now, times, tz, taken, quota or 1).isoformat()
            except (RuntimeError, ValueError):
                nxt = None
            platforms = [{"platform": pl, "label": lb, "enabled": en} for cid, pl, lb, en in acc_rows if cid == ch_id]
            channels.append({
                "id": ch_id, "name": name, "status": status, "daily_quota": quota or 1,
                "timezone": tz, "publish_times": times, "next_slot": nxt, "accounts": platforms,
            })
    pub_fields = ["production_id", "production_status", "channel_id", "channel", "topic", "publication_id", "platform",
                  "account", "publication_status", "scheduled_for", "published_at", "url", "error", "video_title", "privacy",
                  "approved_by", "approved_at", "metrics_bucket", "metrics", "performance_score", "style", "source"]
    un_fields = ["production_id", "channel_id", "channel", "topic", "publish_at", "style", "source", "approved_by", "approved_at"]
    return {
        "publications": [dict(zip(pub_fields, r)) for r in pub_rows],
        "unscheduled": [dict(zip(un_fields, r)) for r in unsched_rows],
        "channels": channels,
    }


@app.patch("/publications/{pub_id}", dependencies=[Depends(auth)])
def update_publication(pub_id: int, b: PublicationPatch):
    """Reschedule or cancel a scheduled publication from the calendar."""
    import publishing
    with pool.connection() as c:
        row = c.execute(
            "SELECT pu.production_id, pu.status, pu.platform_account_id, pa.channel_id, pu.scheduled_for "
            "FROM publications pu JOIN platform_accounts pa ON pa.id=pu.platform_account_id WHERE pu.id=%s FOR UPDATE",
            (pub_id,),
        ).fetchone()
        if not row:
            raise HTTPException(404, "no such publication")
        pid, status, acc_id, ch_id, prev_slot = row
        if status not in ("scheduled", "failed", "blocked"):
            raise HTTPException(409, f"cannot modify publication with status {status!r}")
        if b.cancel:
            c.execute("UPDATE publications SET status='removed', error='cancelled from schedule' WHERE id=%s", (pub_id,))
            left = c.execute(
                "SELECT count(*) FROM publications pu JOIN platform_accounts pa ON pa.id=pu.platform_account_id "
                "WHERE pu.production_id=%s AND pa.platform<>'dryrun' AND pu.status<>'removed'", (pid,)).fetchone()[0]
            if left == 0:
                c.execute("UPDATE productions SET status='approved', updated_at=now() WHERE id=%s AND status='scheduled'", (pid,))
            event(c, b.actor, "publication", pub_id, "publication_cancelled", {"production_id": pid})
            return {"id": pub_id, "status": "removed"}
        if b.scheduled_for is None or b.scheduled_for.tzinfo is None:
            raise HTTPException(422, "scheduled_for must include a time zone")
        taken = [r[0] for r in c.execute(
            "SELECT scheduled_for FROM publications WHERE platform_account_id=%s AND id<>%s AND status NOT IN ('failed','removed','blocked')",
            (acc_id, pub_id))]
        bad = publishing.slot_problems(datetime.now(timezone.utc), b.scheduled_for, taken, lead_min=10)
        if bad:
            raise HTTPException(422, "publish time " + "; ".join(bad))
        c.execute("UPDATE publications SET scheduled_for=%s, status='scheduled', error=NULL WHERE id=%s", (b.scheduled_for, pub_id))
        event(c, b.actor, "publication", pub_id, "publication_rescheduled", {
            "production_id": pid, "from": prev_slot.isoformat() if prev_slot else None, "to": b.scheduled_for.isoformat(),
        })
        return {"id": pub_id, "status": "scheduled", "scheduled_for": b.scheduled_for.isoformat()}


@app.post("/publications/{pub_id}/retry", dependencies=[Depends(auth)])
def retry_publication(pub_id: int, actor: str = "admin"):
    """Retry a failed or blocked publication if its approval hashes still match."""
    with pool.connection() as c:
        row = c.execute(
            "SELECT pu.production_id, pu.status, ap.render_sha256, ap.metadata_sha256 "
            "FROM publications pu JOIN approvals ap ON ap.id=pu.approval_id WHERE pu.id=%s FOR UPDATE",
            (pub_id,),
        ).fetchone()
        if not row:
            raise HTTPException(404, "no such publication")
        pid, status, r_sha, m_sha = row
        if status not in ("failed", "blocked"):
            raise HTTPException(409, f"publication is {status!r}, not failed or blocked")
        cur = dict(c.execute(
            "SELECT DISTINCT ON (kind) kind, sha256 FROM artifacts WHERE production_id=%s AND kind IN ('render','metadata') "
            "ORDER BY kind, version DESC", (pid,)).fetchall())
        if cur.get("render") != r_sha or cur.get("metadata") != m_sha:
            raise HTTPException(409, "approved files changed; review and approve the video again")
        c.execute("UPDATE publications SET status='scheduled', error=NULL, scheduled_for=greatest(scheduled_for, now()) WHERE id=%s", (pub_id,))
        event(c, actor, "publication", pub_id, "publication_retried", {"production_id": pid})
        return {"id": pub_id, "status": "scheduled"}


@app.get("/productions/{pid}/detail", dependencies=[Depends(auth)])
def production_detail(pid: str):
    """Everything the review page shows. File paths are relative to the project folder (= the NAS layout)."""
    with pool.connection() as c:
        row = c.execute(
            "SELECT p.id, p.channel_id, ch.name, p.status, p.template, p.hook_type, p.persona, p.voice_speed, p.storage_path, p.created_at, "
            "t.title, t.score, t.score_breakdown->>'class', p.source, "
            "(SELECT name FROM uploads u WHERE u.production_id=p.id) FROM productions p JOIN channels ch ON ch.id=p.channel_id "
            "JOIN topics t ON t.id=p.topic_id WHERE p.id=%s", (pid,)).fetchone()
        if not row:
            raise HTTPException(404, "no such production")
        d = dict(zip(["id", "channel_id", "channel", "status", "template", "hook_type", "persona", "voice_speed", "storage_path",
                      "created_at", "topic", "topic_score", "topic_class", "source", "upload_name"], row))
        arts = c.execute("SELECT DISTINCT ON (kind) kind, path, meta, version FROM artifacts WHERE production_id=%s ORDER BY kind, version DESC", (pid,)).fetchall()
        rel = lambda p: p[len(d["storage_path"]) + 1:] if p.startswith(d["storage_path"]) else None
        a = {k: {"path": rel(p), "meta": m, "version": v} for k, p, m, v in arts}
        def read(kind):
            try:
                return open(dict((k, p) for k, p, _, _ in arts)[kind]).read()
            except Exception:
                return None
        qa = c.execute("SELECT passed, score, checks, created_at FROM qa_reports WHERE production_id=%s ORDER BY id DESC LIMIT 1", (pid,)).fetchone()
        fb = c.execute("SELECT decision, reasons, notes, reviewer, created_at FROM feedback WHERE production_id=%s ORDER BY created_at", (pid,)).fetchall()
        bot_fb = c.execute("SELECT decision, confidence, reasons, notes, model, created_at FROM bot_reviews "
                           "WHERE production_id=%s ORDER BY created_at", (pid,)).fetchall()
        tags = c.execute("SELECT value->'tags' FROM settings WHERE key='feedback'").fetchone()[0]
        log = c.execute("SELECT at, actor, action FROM events WHERE entity='production' AND entity_id=%s ORDER BY id DESC LIMIT 40", (pid,)).fetchall()
        choices = c.execute("SELECT DISTINCT ON (meta->>'archetype') path, meta->>'thumb_text', version FROM artifacts WHERE production_id=%s AND kind='thumbnail' "
                            "AND meta ? 'archetype' AND meta->>'render_sha256'=(SELECT sha256 FROM artifacts WHERE production_id=%s AND kind='render' ORDER BY version DESC LIMIT 1) "
                            "ORDER BY meta->>'archetype', version DESC", (pid, pid)).fetchall()
        credits = c.execute("SELECT a.provider, a.attribution, a.url, a.license FROM assets a JOIN production_assets pa ON pa.asset_id=a.id "
                            "WHERE pa.production_id=%s ORDER BY a.id", (pid,)).fetchall()
    sheet = json.loads(read("factsheet") or "{}")
    d.update({
        "video": a.get("render", {}).get("path"), "vtt": a.get("vtt", {}).get("path"), "thumbnail": a.get("thumbnail", {}).get("path"),
        # every picture the thumbnail test may put live, the uploaded one first; none when the owner set their own
        "thumbnail_tests": [{"path": rel(p), "text": t} for p, t, _ in sorted(choices, key=lambda r: -r[2])]
                           if "archetype" in (a.get("thumbnail", {}).get("meta") or {}) else [],
        "script": a.get("script", {}).get("meta", {}).get("text"), "script_meta": {k: v for k, v in a.get("script", {}).get("meta", {}).items() if k != "text"},
        "metadata": json.loads(read("metadata") or "{}"), "facts": sheet.get("facts", []), "source_url": sheet.get("source_url"),
        "subtitles_qa": a.get("srt", {}).get("meta"), "narration": a.get("narration", {}).get("meta"),
        "qa": dict(zip(["passed", "score", "checks", "created_at"], qa)) if qa else None,
        "feedback": [dict(zip(["decision", "reasons", "notes", "reviewer", "created_at"], f)) for f in fb],
        "bot_reviews": [dict(zip(["decision", "confidence", "reasons", "notes", "model", "created_at"], f)) for f in bot_fb],
        "credits": [dict(zip(["provider", "attribution", "url", "license"], r)) for r in credits],
        "log": [dict(zip(["at", "actor", "action"], r)) for r in log],
        "tags": {"good": sorted(k for k, v in tags.items() if v.get("positive")), "bad": sorted(k for k, v in tags.items() if not v.get("positive"))},
    })
    return d


@app.get("/lessons", dependencies=[Depends(auth)])
def get_lessons(channel: str):
    import learning
    with pool.connection() as c:
        return {"lessons": learning.channel_lessons(c, channel),
                **{col: learning.arm_stats(c, channel, col) for col in ("template", "hook_type", "persona", "voice_speed", "formula_id")}}


@app.post("/productions", dependencies=[Depends(auth)], status_code=201)
def start_production_now(topic_id: int, format: Literal["short-9x16", "long-16x9"] = "short-9x16"):
    """Start a production for a specific topic (manual override; the feeder does this for active channels). long-16x9 makes an episode."""
    if format == "long-16x9":
        with pool.connection() as c:
            if c.execute("SELECT 1 FROM productions WHERE topic_id=%s AND format=%s AND parent_id IS NULL AND status NOT IN ('rejected','failed')", (topic_id, format)).fetchone():
                raise HTTPException(409, "this topic already has an episode")
        return create_job(JobIn(kind="start_production", payload={"topic_id": topic_id, "format": format}))
    return create_job(JobIn(kind="start_production", payload={"topic_id": topic_id}, idempotency_key=f"start-topic-{topic_id}"))


@app.post("/jobs", dependencies=[Depends(auth)], status_code=201)
def create_job(j: JobIn):
    if j.kind not in handlers.REGISTRY:
        raise HTTPException(422, f"unknown job kind {j.kind!r}; known: {sorted(handlers.REGISTRY)}")
    with pool.connection() as c:
        # Idempotent: the same key returns the existing job instead of creating a second one.
        row = c.execute(
            f"INSERT INTO jobs (kind, payload, priority, max_attempts, timeout_s, production_id, idempotency_key) "
            f"VALUES (%s,%s,%s,%s,%s,%s,%s) ON CONFLICT (idempotency_key) DO UPDATE SET idempotency_key=EXCLUDED.idempotency_key "
            f"RETURNING {JOB_COLS}",
            (j.kind, Jsonb(j.payload), j.priority, j.max_attempts, j.timeout_s, j.production_id, j.idempotency_key)).fetchone()
        event(c, "api", "job", row[0], "create", {"kind": j.kind})
    return job_dict(row)


@app.get("/jobs/{job_id}", dependencies=[Depends(auth)])
def get_job(job_id: int):
    with pool.connection() as c:
        row = c.execute(f"SELECT {JOB_COLS} FROM jobs WHERE id=%s", (job_id,)).fetchone()
    if not row:
        raise HTTPException(404, "no such job")
    return job_dict(row)


@app.get("/jobs", dependencies=[Depends(auth)])
def list_jobs(status: str | None = None, limit: int = 50):
    with pool.connection() as c:
        rows = c.execute(f"SELECT {JOB_COLS} FROM jobs WHERE (%s::text IS NULL OR status=%s) ORDER BY id DESC LIMIT %s",
                         (status, status, min(limit, 500))).fetchall()
    return [job_dict(r) for r in rows]


@app.post("/channels/{channel_id}/reset", dependencies=[Depends(auth)])
def reset_channel_now(channel_id: str):
    """Manual pipeline reset: clear a channel's in-flight productions and start fresh."""
    with pool.connection() as c:
        if not c.execute("SELECT 1 FROM channels WHERE id=%s", (channel_id,)).fetchone():
            raise HTTPException(404, "unknown channel")
        return {"channel_id": channel_id, "cleared": reset_channel(c, channel_id, "manual reset")}


@app.post("/jobs/{job_id}/retry", dependencies=[Depends(auth)])
def retry_job(job_id: int):
    """Manual retry from the dead-letter queue: resets attempts."""
    with pool.connection() as c:
        row = c.execute(f"UPDATE jobs SET status='queued', attempts=0, run_after=now(), error=NULL WHERE id=%s AND status IN ('dead','failed') RETURNING {JOB_COLS}", (job_id,)).fetchone()
        if not row:
            raise HTTPException(409, "job is not dead or failed")
        event(c, "api", "job", job_id, "manual_retry")
    return job_dict(row)


@app.post("/research/run-all", dependencies=[Depends(auth)], status_code=201)
def research_run_all():
    """Called daily by n8n (FPH WF-001). One research job per non-retired channel, at most one per channel per day."""
    today = time.strftime("%Y-%m-%d")
    with pool.connection() as c:
        chans = [r[0] for r in c.execute("SELECT id FROM channels WHERE status <> 'retired' "
                                        "AND (strategy ? 'wikipedia_categories' OR strategy ? 'rss') ORDER BY id")]
    return [create_job(JobIn(kind="research", payload={"channel_id": ch}, timeout_s=1800, idempotency_key=f"research-{ch}-{today}")) for ch in chans]


@app.post("/pipeline/feed", dependencies=[Depends(auth)])
def pipeline_feed():
    """Run the feeder now instead of waiting for its next tick."""
    curated.tick()
    return [{"kind": k, "payload": p} for k, p in feed_once()]


@app.get("/pipeline", dependencies=[Depends(auth)])
def pipeline_status():
    """Pool sizes per stage, for the dashboard."""
    with pool.connection() as c:
        topics = c.execute("SELECT channel_id, status, (qa->>'passed')::boolean, count(*) FROM topics GROUP BY 1,2,3 ORDER BY 1,2").fetchall()
        jobs = c.execute("SELECT kind, status, count(*) FROM jobs GROUP BY 1,2 ORDER BY 1,2").fetchall()
    return {"topics": [dict(zip(["channel_id", "status", "qa_passed", "n"], r)) for r in topics],
            "jobs": [dict(zip(["kind", "status", "n"], r)) for r in jobs]}


@app.get("/topics", dependencies=[Depends(auth)])
def topics(channel: str | None = None, status: str | None = None, limit: int = 50):
    with pool.connection() as c:
        rows = c.execute(
            "SELECT t.id, t.channel_id, t.title, t.status, t.score, t.score_breakdown->>'class', t.created_at, "
            "coalesce(array_agg(s.url) FILTER (WHERE s.url IS NOT NULL), '{}') "
            "FROM topics t LEFT JOIN topic_sources ts ON ts.topic_id=t.id LEFT JOIN sources s ON s.id=ts.source_id "
            "WHERE (%s::text IS NULL OR t.channel_id=%s) AND (%s::text IS NULL OR t.status=%s) "
            "GROUP BY t.id ORDER BY t.score DESC NULLS LAST LIMIT %s",
            (channel, channel, status, status, min(limit, 500))).fetchall()
    return [dict(zip(["id", "channel_id", "title", "status", "score", "class", "created_at", "sources"], r)) for r in rows]


class TopicDecision(BaseModel):
    status: str = Field(pattern="^(approved|rejected|candidate)$")
    actor: str = Field(min_length=1, max_length=100)


class TopicGate(BaseModel):
    required: bool
    actor: str = Field(min_length=1, max_length=100)


@app.get("/topic-queue", dependencies=[Depends(auth)])
def topic_queue():
    """Topics that could be produced next, plus the ones the owner already decided on."""
    with pool.connection() as c:
        required = c.execute("SELECT coalesce((value->>'require_topic_approval')::boolean, false) FROM settings WHERE key='content'").fetchone()[0]
        rows = c.execute(
            "SELECT * FROM (SELECT t.id, t.channel_id, ch.name, t.title, t.status, t.score, "
            "row_number() OVER (PARTITION BY t.channel_id ORDER BY (t.status='approved') DESC, t.score DESC) AS n "
            "FROM topics t JOIN channels ch ON ch.id=t.channel_id WHERE (t.qa->>'passed')::boolean AND t.status IN ('candidate','research','approved') "
            "AND t.id NOT IN (SELECT topic_id FROM productions)) x WHERE n <= 15 ORDER BY channel_id, n").fetchall()
    return {"required": required, "topics": [dict(zip(["id", "channel_id", "channel", "title", "status", "score"], r[:6])) for r in rows]}


@app.post("/topics/{tid}", dependencies=[Depends(auth)])
def decide_topic(tid: int, d: TopicDecision):
    with pool.connection() as c:
        row = c.execute("UPDATE topics SET status=%s WHERE id=%s AND status IN ('candidate','research','approved','rejected') "
                        "AND id NOT IN (SELECT topic_id FROM productions) RETURNING id", (d.status, tid)).fetchone()
        if not row:
            raise HTTPException(409, "that topic is already in production")
        event(c, d.actor, "topic", tid, f"topic_{d.status}")
    return {"id": tid, "status": d.status}


@app.put("/topic-gate", dependencies=[Depends(auth)])
def topic_gate(g: TopicGate):
    with pool.connection() as c:
        c.execute("UPDATE settings SET value = value || %s WHERE key='content'", (Jsonb({"require_topic_approval": g.required}),))
        event(c, g.actor, "setting", "content", "topic_approval_required", {"required": g.required})
    return {"required": g.required}


@app.post("/notify/test", dependencies=[Depends(auth)])
def notify_test():
    if not telegram("FPHouse: test alert from the worker on emeruth. Alerts are working."):
        raise HTTPException(503, "Telegram not configured or unreachable: check TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID in .env")
    return {"sent": True}


@app.get("/workers", dependencies=[Depends(auth)])
def workers():
    with pool.connection() as c:
        rows = c.execute(
            "SELECT w.name, w.kind, w.host, CASE WHEN w.heartbeat_at = 'epoch' THEN 'off' WHEN w.heartbeat_at < now() - interval '90 seconds' THEN 'down' ELSE w.state END, "
            "w.current_job, w.heartbeat_at, j.kind, coalesce(j.payload->>'production_id', j.payload->>'channel_id', j.payload->>'publication_id'), "
            # emotion signals: how long the current job has run, how the last one ended and when, and the queue for this worker's kinds
            "extract(epoch FROM now() - j.started_at)::int, lj.status, extract(epoch FROM now() - lj.finished_at)::int, "
            "(SELECT count(*) FROM jobs q WHERE q.status='queued' AND q.kind = ANY(string_to_array(w.kind, '+'))), "
            # what it last accomplished (for the office's dream bubbles)
            "ld.kind, coalesce(ld.payload->>'production_id', ld.payload->>'channel_id', ld.payload->>'publication_id') "
            "FROM workers w LEFT JOIN jobs j ON j.id=w.current_job AND w.state='working' "
            "LEFT JOIN LATERAL (SELECT status, finished_at FROM jobs x WHERE x.worker=w.name AND x.status IN ('done','dead','failed','queued') "
            "  AND x.finished_at IS NOT NULL ORDER BY x.finished_at DESC LIMIT 1) lj ON true "
            "LEFT JOIN LATERAL (SELECT kind, payload FROM jobs y WHERE y.worker=w.name AND y.status='done' ORDER BY y.finished_at DESC LIMIT 1) ld ON true "
            "ORDER BY w.name").fetchall()
        q = dict(c.execute("SELECT status, count(*) FROM jobs GROUP BY status").fetchall())
        queued = dict(c.execute("SELECT kind, count(*) FROM jobs WHERE status='queued' GROUP BY kind").fetchall())
        # how much each bot has finished (it dreams about this while it rests)
        done = {w: (t, a) for w, t, a in c.execute(
            "SELECT worker, count(*) FILTER (WHERE finished_at > now() - interval '24 hours'), count(*) FROM jobs "
            "WHERE status='done' AND worker IS NOT NULL GROUP BY worker").fetchall()}
    return {"workers": [{**dict(zip(["name", "kind", "host", "state", "current_job", "heartbeat_at", "job_kind", "job_target",
                                     "job_seconds", "last_status", "last_ago_s", "queued", "done_kind", "done_target"], r)),
                         "done_today": done.get(r[0], (0, 0))[0], "done_total": done.get(r[0], (0, 0))[1]} for r in rows],
            "jobs": q, "queued_by_kind": queued}


@app.get("/reports", dependencies=[Depends(auth)])
def reports(limit: int = 30):
    with pool.connection() as c:
        rows = c.execute("SELECT kind, period, body, created_at FROM reports ORDER BY created_at DESC LIMIT %s", (min(limit, 200),)).fetchall()
        alerts = c.execute("SELECT key, state, message, opened_at, updated_at FROM alerts ORDER BY updated_at DESC LIMIT 20").fetchall()
    return {"reports": [dict(zip(["kind", "period", "body", "created_at"], r)) for r in rows],
            "alerts": [dict(zip(["key", "state", "message", "opened_at", "updated_at"], a)) for a in alerts]}


@app.post("/reports/{kind}", dependencies=[Depends(auth)], status_code=201)
def report_now(kind: str):
    if kind not in ("daily", "weekly"):
        raise HTTPException(422, "kind must be daily or weekly")
    return create_job(JobIn(kind="report", payload={"kind": kind}))


@app.get("/stats", dependencies=[Depends(auth)])
def stats_view(range: str = "24h"):
    """Throughput and gauge series for the Overview statistics tab."""
    with pool.connection() as c:
        return stats.build(c, range)


class AutonomyIn(BaseModel):
    autonomy_tier: int | None = Field(default=None, ge=1, le=3)
    reset_circuit_breaker: bool = False
    actor: str = Field(default="admin", min_length=1, max_length=100)


@app.patch("/channels/{channel_id}/autonomy", dependencies=[Depends(auth)])
def update_channel_autonomy(channel_id: str, body: AutonomyIn):
    """Phase 11: Set per-channel autonomy tier (1=Supervised, 2=Spot-Check, 3=Autonomous) or reset a tripped circuit-breaker,
    which also approves the videos the bot passed while it was tripped."""
    with pool.connection() as c:
        row = c.execute(
            "SELECT coalesce(autonomy_tier, 2), coalesce(circuit_breaker, '{}'::jsonb) FROM channels WHERE id=%s",
            (channel_id,),
        ).fetchone()
        if not row:
            raise HTTPException(404, f"no channel {channel_id}")
        cur_tier, cur_cb = row
        new_tier = int(body.autonomy_tier) if body.autonomy_tier is not None else int(cur_tier)
        new_cb = {"tripped": False, "reset_at": datetime.now(timezone.utc).isoformat(), "reset_by": body.actor} if body.reset_circuit_breaker else cur_cb
        c.execute("UPDATE channels SET autonomy_tier=%s, circuit_breaker=%s WHERE id=%s", (new_tier, Jsonb(new_cb), channel_id))
        event(c, body.actor, "channel", channel_id, "autonomy_updated",
              {"autonomy_tier": new_tier, "reset_circuit_breaker": body.reset_circuit_breaker})
        released = []
        if body.reset_circuit_breaker:
            import review_bot
            released = review_bot.release_held(c, channel_id, new_tier, body.actor)
    return {"channel_id": channel_id, "autonomy_tier": new_tier, "circuit_breaker": new_cb, "released": released}


@app.get("/portfolio", dependencies=[Depends(auth)])
def portfolio_view():
    """One read for the Portfolio page: production, review, learning and (when it exists) audience data per channel."""
    with pool.connection() as c:
        chans = c.execute("SELECT id, name, status, pause_reason, strategy->'qa', voice_profile->>'voice', coalesce(autonomy_tier, 2), coalesce(circuit_breaker, '{}'::jsonb) FROM channels ORDER BY id").fetchall()
        prod = c.execute("SELECT channel_id, status, count(*) FROM productions GROUP BY 1, 2").fetchall()
        fb = c.execute("SELECT channel_id, decision, count(*) FROM feedback GROUP BY 1, 2").fetchall()
        reasons = c.execute(
            "SELECT f.channel_id, r.reason, count(*) FROM feedback f "
            "CROSS JOIN LATERAL unnest(f.reasons) AS r(reason) "
            "GROUP BY f.channel_id, r.reason ORDER BY 3 DESC"
        ).fetchall()
        review = {r[0]: r[1:] for r in c.execute(
            "SELECT DISTINCT ON (channel_id) channel_id, class, reasons, stats, created_at FROM channel_reviews ORDER BY channel_id, created_at DESC")}
        aud = {r[0]: r[1:] for r in c.execute(
            "SELECT pa.channel_id, count(*), percentile_cont(0.5) WITHIN GROUP (ORDER BY (ms.metrics->>'views')::numeric), "
            "sum((ms.metrics->>'estimatedRevenue')::numeric) FROM metrics_snapshots ms JOIN publications pu ON pu.id=ms.publication_id "
            "JOIN platform_accounts pa ON pa.id=pu.platform_account_id WHERE ms.age_bucket='7d' AND pa.platform<>'dryrun' GROUP BY 1")}
        topics = dict(c.execute("SELECT channel_id, count(*) FROM topics WHERE (qa->>'passed')::boolean AND status IN ('candidate','research','approved') GROUP BY 1").fetchall())
        totals = {
            "videos_rendered": c.execute("SELECT count(DISTINCT production_id) FROM artifacts WHERE kind='render'").fetchone()[0],
            "awaiting_review": c.execute("SELECT count(*) FROM productions WHERE status='awaiting_review'").fetchone()[0],
            "published": c.execute("SELECT count(*) FROM productions WHERE status='published'").fetchone()[0],
            "ready_last_24h": c.execute("SELECT count(*) FROM events WHERE action='awaiting_review' AND at > now() - interval '24 hours'").fetchone()[0],
            "paid_ai_usd": float(c.execute("SELECT coalesce(sum(cost_usd),0) FROM ai_usage").fetchone()[0]),
            "llm_calls": c.execute("SELECT count(*) FROM ai_usage").fetchone()[0],
            "nas": (c.execute("SELECT value FROM settings WHERE key='nas_usage'").fetchone() or [None])[0],
        }
    import learning
    out = []
    with pool.connection() as c:
        content = c.execute("SELECT value FROM settings WHERE key='content'").fetchone()[0]
        import formulas as _formulas
        active_formula_ids = [f["id"] for f in _formulas.active_formulas(c)]
        for ch, name, status, why, qa, voice, tier, cb in chans:
            strat = c.execute("SELECT strategy FROM channels WHERE id=%s", (ch,)).fetchone()[0]
            options = {"template": content["templates"], "hook_type": content["hooks"], "persona": [p["id"] for p in strat.get("personas", [])]}
            if active_formula_ids:
                options["formula_id"] = active_formula_ids
            best = {}
            for col, opts in options.items():
                best[col] = learning.summarize_arms(learning.arm_stats(c, ch, col), opts)
            out.append({"id": ch, "name": name, "status": status, "pause_reason": why, "qa": qa, "voice": voice,
                        "autonomy_tier": int(tier), "circuit_breaker": cb or {"tripped": False},
                        "productions": {s: n for c_, s, n in prod if c_ == ch}, "decisions": {d: n for c_, d, n in fb if c_ == ch},
                        "reasons": [[r, n] for c_, r, n in reasons if c_ == ch][:6], "learning": best, "topics_ready": topics.get(ch, 0),
                        "review": dict(zip(["class", "reasons", "stats", "at"], review[ch])) if ch in review else None,
                        "audience": dict(zip(["videos_7d", "median_views_7d", "est_revenue_usd"], aud[ch])) if ch in aud else None})
        styles = style_scores(c)
        episodes = longform.scoreboard(c)
    return {"channels": out, "totals": totals, "styles": styles, "episodes": episodes}


def style_scores(c):
    """How each visual style is doing across channels: reviews and 7-day audience score. Display only."""
    import style_registry
    videos = dict(c.execute("SELECT style, count(*) FROM productions WHERE style IS NOT NULL GROUP BY 1").fetchall())
    reviews = {r[0]: r[1:] for r in c.execute(
        "SELECT style, count(*) FILTER (WHERE decision='approve'), count(*) FILTER (WHERE decision<>'approve') "
        "FROM feedback WHERE style IS NOT NULL GROUP BY 1").fetchall()}
    audience = {r[0]: r[1:] for r in c.execute(
        "SELECT p.style, count(*), avg(ms.score) FROM metrics_snapshots ms JOIN publications pu ON pu.id=ms.publication_id "
        "JOIN productions p ON p.id=pu.production_id WHERE ms.age_bucket='7d' AND ms.score IS NOT NULL AND p.style IS NOT NULL "
        "GROUP BY 1").fetchall()}
    out = []
    for sid in dict.fromkeys([*style_registry.find(), *videos]):
        yes, no = reviews.get(sid, (0, 0))
        n, score = audience.get(sid, (0, None))
        out.append({"id": sid, "videos": videos.get(sid, 0), "approved": yes, "not_approved": no,
                    "approval_pct": round(100 * yes / (yes + no)) if yes + no else None,
                    "audience_videos": n, "audience_score": None if score is None else round(float(score))})
    return out
