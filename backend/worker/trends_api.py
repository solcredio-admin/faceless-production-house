"""FastAPI router for Phase 9: Trends Pool, Versioned Formulas Registry, and Educational Outliers."""
from datetime import datetime
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

import formulas
import trends
from curated import event


class PromoteIn(BaseModel):
    channel_id: str = Field(min_length=2, max_length=32)
    actor: str = Field(default="admin", min_length=1, max_length=100)


class DismissIn(BaseModel):
    actor: str = Field(default="admin", min_length=1, max_length=100)


class FormulaCreateIn(BaseModel):
    id: str = Field(min_length=3, max_length=61)
    name: str = Field(min_length=3, max_length=120)
    status: str = Field(default="active")
    origin: str = Field(default="manual")
    topic_archetype: str = Field(default="breaking_discovery", min_length=2, max_length=80)
    hook_pattern: str = Field(default="question", min_length=2, max_length=60)
    narrative_arc: str = Field(default="explainer", min_length=2, max_length=60)
    pacing_target: dict = Field(default_factory=dict)
    visual_style: str | None = None
    title_pattern: str = Field(default="mystery_object", min_length=2, max_length=60)
    audio_mood: str = Field(default="curious")
    spec: dict = Field(default_factory=dict)
    actor: str = Field(default="admin", min_length=1, max_length=100)


class FormulaPatchIn(BaseModel):
    status: str | None = None
    name: str | None = None
    audio_mood: str | None = None
    visual_style: str | None = None
    actor: str = Field(default="admin", min_length=1, max_length=100)


class OutlierStyleIn(BaseModel):
    rights: bool
    actor: str = Field(default="admin", min_length=1, max_length=100)


def router(pool, auth, enqueue, job_in):
    r = APIRouter(dependencies=[Depends(auth)])

    @r.get("/trends/overview")
    def overview(channel_id: str | None = None):
        with pool.connection() as c:
            cfg_row = c.execute("SELECT value FROM settings WHERE key='trends'").fetchone()
            cfg = cfg_row[0] if cfg_row else {}
            trend_rows = c.execute(
                "SELECT id, normalized, title, summary, signals, source_count, trusted_source_count, "
                "trend_score, velocity_score, edu_score, matched_channels, matched_formula_id, why_scored, "
                "wiki_article, status, first_seen_at, last_seen_at "
                "FROM trends WHERE status IN ('active','promoted') "
                "ORDER BY (status='active') DESC, trend_score DESC, last_seen_at DESC LIMIT 60"
            ).fetchall()
            trend_cols = [
                "id", "normalized", "title", "summary", "signals", "source_count", "trusted_source_count",
                "trend_score", "velocity_score", "edu_score", "matched_channels", "matched_formula_id",
                "why_scored", "wiki_article", "status", "first_seen_at", "last_seen_at",
            ]
            trend_list = []
            for row in trend_rows:
                d = dict(zip(trend_cols, row))
                for k in ("trend_score", "velocity_score", "edu_score"):
                    d[k] = float(d[k]) if d[k] is not None else 0.0
                for k in ("first_seen_at", "last_seen_at"):
                    if d[k] is not None and hasattr(d[k], "isoformat"):
                        d[k] = d[k].isoformat()
                trend_list.append(d)

            formula_list = formulas.formula_scoreboard(c, channel_id=channel_id)

            outlier_rows = c.execute(
                "SELECT id, platform, video_id, channel_handle, channel_title, title, url, published_at, "
                "views, channel_median_views, outlier_ratio, duration_s, extracted_pattern, formula_id, "
                "style_ref_id, analyzed_at "
                "FROM outlier_videos ORDER BY outlier_ratio DESC, analyzed_at DESC LIMIT 40"
            ).fetchall()
            out_cols = [
                "id", "platform", "video_id", "channel_handle", "channel_title", "title", "url", "published_at",
                "views", "channel_median_views", "outlier_ratio", "duration_s", "extracted_pattern", "formula_id",
                "style_ref_id", "analyzed_at",
            ]
            outlier_list = []
            for row in outlier_rows:
                d = dict(zip(out_cols, row))
                d["outlier_ratio"] = float(d["outlier_ratio"]) if d["outlier_ratio"] is not None else 1.0
                for k in ("published_at", "analyzed_at"):
                    if d[k] is not None and hasattr(d[k], "isoformat"):
                        d[k] = d[k].isoformat()
                outlier_list.append(d)

            channels = [
                {"id": ch[0], "name": ch[1], "niche": ch[2]}
                for ch in c.execute("SELECT id, name, niche FROM channels WHERE status='active' ORDER BY id").fetchall()
            ]
            yt_used = trends.youtube_quota_used_today(c)
            yt_budget = int(cfg.get("youtube_daily_quota_budget", 400))

            last_jobs = {}
            for kind in ("trend_radar", "outlier_scan"):
                jr = c.execute(
                    "SELECT id, status, result, error, created_at, finished_at FROM jobs "
                    "WHERE kind=%s ORDER BY id DESC LIMIT 1",
                    (kind,),
                ).fetchone()
                if jr:
                    last_jobs[kind] = {
                        "id": jr[0],
                        "status": jr[1],
                        "result": jr[2],
                        "error": jr[3],
                        "created_at": jr[4].isoformat() if jr[4] else None,
                        "finished_at": jr[5].isoformat() if jr[5] else None,
                    }

        return {
            "trends": trend_list,
            "formulas": formula_list,
            "outliers": outlier_list,
            "channels": channels,
            "quota": {"youtube_used_24h": yt_used, "youtube_daily_budget": yt_budget},
            "jobs": last_jobs,
        }

    @r.post("/trends/radar/run", status_code=202)
    def run_radar_now():
        job = enqueue(job_in(kind="trend_radar", payload={}, priority=140, max_attempts=2, timeout_s=600))
        return {"job_id": job["id"], "status": job["status"]}

    @r.post("/trends/outliers/run", status_code=202)
    def run_outliers_now():
        job = enqueue(job_in(kind="outlier_scan", payload={}, priority=155, max_attempts=2, timeout_s=600))
        return {"job_id": job["id"], "status": job["status"]}

    @r.post("/trends/{trend_id}/promote")
    def promote(trend_id: int, body: PromoteIn):
        with pool.connection() as c:
            if not c.execute("SELECT 1 FROM channels WHERE id=%s", (body.channel_id,)).fetchone():
                raise HTTPException(404, f"no channel {body.channel_id}")
            try:
                res = trends.promote_trend(c, trend_id, body.channel_id)
            except ValueError as e:
                raise HTTPException(404, str(e))
            event(c, body.actor, "trend", trend_id, "promote", res)
        return res

    @r.post("/trends/{trend_id}/dismiss")
    def dismiss(trend_id: int, body: DismissIn):
        with pool.connection() as c:
            n = c.execute("UPDATE trends SET status='dismissed' WHERE id=%s", (trend_id,)).rowcount
            if not n:
                raise HTTPException(404, f"no trend {trend_id}")
            event(c, body.actor, "trend", trend_id, "dismiss")
        return {"id": trend_id, "status": "dismissed"}

    @r.post("/formulas", status_code=201)
    def create_formula(body: FormulaCreateIn):
        with pool.connection() as c:
            try:
                created = formulas.upsert_formula(c, body.model_dump())
            except ValueError as e:
                raise HTTPException(422, str(e))
            event(c, body.actor, "formula", created["id"], "upsert", {"version": created["version"]})
        return created

    @r.patch("/formulas/{formula_id}")
    def patch_formula(formula_id: str, body: FormulaPatchIn):
        with pool.connection() as c:
            cur = formulas.get_formula(c, formula_id)
            if not cur:
                raise HTTPException(404, f"no formula {formula_id}")
            status = body.status or cur["status"]
            if status not in formulas.VALID_STATUSES:
                raise HTTPException(422, f"invalid status: {status}")
            mood = body.audio_mood or cur["audio_mood"]
            if mood not in formulas.VALID_MOODS:
                raise HTTPException(422, f"invalid audio_mood: {mood}")
            name = (body.name or cur["name"]).strip()
            vstyle = body.visual_style if body.visual_style is not None else cur["visual_style"]
            c.execute(
                "UPDATE formulas SET status=%s, name=%s, audio_mood=%s, visual_style=%s, updated_at=now() WHERE id=%s",
                (status, name, mood, vstyle, formula_id),
            )
            event(c, body.actor, "formula", formula_id, "update", {"status": status})
            updated = formulas.get_formula(c, formula_id)
        return updated

    @r.post("/trends/outliers/{outlier_id}/analyze-style", status_code=202)
    def analyze_outlier_style(outlier_id: int, body: OutlierStyleIn):
        if not body.rights:
            raise HTTPException(422, "confirm you have rights to analyze this reference video")
        with pool.connection() as c:
            row = c.execute("SELECT url, title FROM outlier_videos WHERE id=%s", (outlier_id,)).fetchone()
            if not row:
                raise HTTPException(404, f"no outlier {outlier_id}")
            url, _ = row
            style_id = f"ref-{datetime.now().strftime('%Y%m%d-%H%M%S')}"
            job = enqueue(job_in(
                kind="style_reference",
                payload={"style_id": style_id, "url": url, "outlier_id": outlier_id},
                priority=120,
                max_attempts=1,
                timeout_s=1800,
            ))
            c.execute("UPDATE outlier_videos SET style_ref_id=%s WHERE id=%s", (style_id, outlier_id))
            event(c, body.actor, "outlier_video", outlier_id, "analyze_style", {"style_id": style_id, "job_id": job["id"]})
        return {"outlier_id": outlier_id, "style_id": style_id, "job_id": job["id"]}

    return r
