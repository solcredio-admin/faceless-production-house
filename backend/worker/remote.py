"""Render jobs executed by the renderer service (worker/mac, on emeruth). This API stays the only database client:
claim -> inputs + files -> heartbeat -> upload the MP4 (or fail, or hand the job back unharmed). Same jobs table, reaper and self-heal as local runners.
"""
import hashlib, json

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse
from pydantic import AwareDatetime, BaseModel, Field

import curated_stages
import render
import sound
import style_registry
from motion_plan import build_plan
from production import latest, save_artifact, set_status, style_for

MAX_UPLOAD = 800 * 1024 * 1024   # 10 min of 1080p at the 8 Mbit/s cap


class Worker(BaseModel):
    worker: str = Field(min_length=1, max_length=100)
    host: str = Field("remote", max_length=100)
    error: str = Field("", max_length=4000)
    kinds: list[str] = Field(default_factory=lambda: ["render"], max_length=4)


class Storyboard(BaseModel):
    worker: str = Field(min_length=1, max_length=100)
    reply: str = Field(max_length=200_000)


class Usage(BaseModel):
    worker: str = Field(min_length=1, max_length=100)
    task: str = Field(max_length=50)
    provider: str = Field(max_length=100)
    model: str = Field(max_length=100)
    input_tokens: int = Field(0, ge=0)
    output_tokens: int = Field(0, ge=0)
    seconds: float = Field(0, ge=0)


class Release(BaseModel):
    worker: str = Field(min_length=1, max_length=100)
    retry_at: AwareDatetime | None = None
    why: str = Field("", max_length=1000)
    broken: bool = False


def file_ref(c, pid, kind):
    row = c.execute("SELECT id, sha256 FROM artifacts WHERE production_id=%s AND kind=%s ORDER BY version DESC LIMIT 1", (pid, kind)).fetchone()
    return {"id": row[0], "sha256": row[1]} if row else None


def render_inputs(c, pid):
    """Everything a renderer needs. Music and SFX are made here, so both renderers mix the same files."""
    strategy, fmt = c.execute("SELECT ch.strategy, p.format FROM productions p JOIN channels ch ON ch.id=p.channel_id WHERE p.id=%s", (pid,)).fetchone()
    cfg = render.frame(c.execute("SELECT value FROM settings WHERE key='render'").fetchone()[0], fmt)
    board = json.loads(latest(c, pid, "storyboard")[0].read_text())
    words = json.loads(latest(c, pid, "words")[0].read_text())
    audio_s = float(latest(c, pid, "narration")[1]["duration_s"])
    style_id = style_for(c, pid)
    plan = build_plan(style_id, board, words, audio_s)
    accents = [x["start"] for x in plan["counters"]] + [x["start"] for x in plan["callouts"]]
    sfx_pack = style_registry.load(style_id).get("sfx_pack", "")
    times = render.scene_times(board["scenes"], words, audio_s)
    if spans := render.chapter_spans(board, times):  # an episode marks its chapters, not every one of its scenes
        times, accents = [(s, e) for _, s, e in spans], []
    sound.prepare(c, pid, times, cfg,
                  accent_times=accents, mood=board.get("music_mood") or strategy.get("music_mood", ""), sfx_pack=sfx_pack)
    cues = []
    if file_ref(c, pid, "sfx_cues"):  # [{"at_s": 1.5, "kind": "<artifact kind of the sound>", "gain_db": -6}]
        for cue in json.loads(latest(c, pid, "sfx_cues")[0].read_text()):
            ref = file_ref(c, pid, cue["kind"])
            if not ref:
                raise RuntimeError(f"SFX cue names {cue['kind']!r}, which has no file")
            cues.append({"at_s": cue["at_s"], "gain_db": cue.get("gain_db", 0), "file": ref})
    plan["topic"] = c.execute("SELECT t.title FROM productions p JOIN topics t ON t.id=p.topic_id WHERE p.id=%s", (pid,)).fetchone()[0]
    if strategy.get("partner_name"):
        plan["partner_name"] = strategy["partner_name"]
    return {"production_id": pid, "style_id": style_id, "render": cfg, "brand": strategy["brand"], "storyboard": board,
            "words": words, "audio_s": audio_s, "narration": file_ref(c, pid, "narration"),
            "music": file_ref(c, pid, "music") if cfg.get("music", True) else None, "sfx": cues, "motion_plan": plan}


def router(pool, auth, claim, finish, set_worker, postpone, cli_subs_on=lambda c: True):
    api = APIRouter(prefix="/remote", dependencies=[Depends(auth)])

    def owned(c, job_id, worker):
        """The job, only while this worker still holds it (the reaper may have given it away)."""
        row = c.execute("SELECT id, kind, payload, attempts, max_attempts FROM jobs WHERE id=%s AND status='running' "
                        "AND worker=%s FOR UPDATE", (job_id, worker)).fetchone()
        if not row:
            raise HTTPException(409, "job is not running under this worker")
        return dict(zip(["id", "kind", "payload", "attempts", "max_attempts"], row))

    @api.post("/claim")
    def claim_job(w: Worker):
        kinds = [k for k in w.kinds if k in ("render", "curated_storyboard")]
        if not kinds:
            raise HTTPException(422, "no kind this API hands out")
        with pool.connection() as c:
            if not cli_subs_on(c):  # switched off in the dashboard: production is paused
                set_worker(c, w.worker, "+".join(kinds), "idle", host=w.host)
                return {"job": None}
        return {"job": claim(w.worker, "+".join(kinds), w.host)}

    @api.get("/jobs/{job_id}/inputs")
    def inputs(job_id: int, worker: str):
        with pool.connection() as c:
            job = owned(c, job_id, worker)
            pid = job["payload"]["production_id"]
            try:
                if job["kind"] == "curated_storyboard":
                    previous = c.execute("SELECT error FROM jobs WHERE id=%s", (job_id,)).fetchone()[0]
                    return curated_stages.storyboard_request(c, pid, previous)
                if c.execute("SELECT source FROM productions WHERE id=%s", (pid,)).fetchone()[0] == "video":
                    return curated_stages.render_inputs(c, pid)
                return render_inputs(c, pid)
            except (RuntimeError, ValueError, KeyError) as e:
                raise HTTPException(422, f"{type(e).__name__}: {e}")

    @api.get("/jobs/{job_id}/files/{artifact_id}")
    def download(job_id: int, artifact_id: int, worker: str):
        with pool.connection() as c:
            pid = owned(c, job_id, worker)["payload"]["production_id"]
            row = c.execute("SELECT path FROM artifacts WHERE id=%s AND production_id=%s", (artifact_id, pid)).fetchone()
        if not row:
            raise HTTPException(404, "no such file for this job")
        return FileResponse(row[0])

    @api.post("/jobs/{job_id}/heartbeat")
    def heartbeat(job_id: int, w: Worker):
        with pool.connection() as c:
            owned(c, job_id, w.worker)
            c.execute("UPDATE jobs SET heartbeat_at=now() WHERE id=%s", (job_id,))
            set_worker(c, w.worker, "render", "working", job_id, w.host)
        return {"ok": True}

    @api.post("/jobs/{job_id}/fail")
    def failed(job_id: int, w: Worker):
        with pool.connection() as c:
            job = owned(c, job_id, w.worker)
        finish(job, False, error=w.error or "remote render failed", worker=w.worker)
        return {"ok": True}

    @api.post("/jobs/{job_id}/release")
    def release(job_id: int, r: Release):
        """The renderer hands a job back unharmed: it is being restarted, or the subscriptions are used up until retry_at."""
        with pool.connection() as c:
            job = owned(c, job_id, r.worker)
        if r.retry_at:
            postpone(job, r.retry_at, r.why, r.broken, worker=r.worker)
        else:
            with pool.connection() as c:
                c.execute("UPDATE jobs SET status='queued', worker=NULL, attempts=greatest(attempts-1, 0), run_after=now() WHERE id=%s", (job_id,))
        return {"ok": True}

    @api.post("/jobs/{job_id}/usage")
    def usage(job_id: int, u: Usage):
        with pool.connection() as c:
            pid = owned(c, job_id, u.worker)["payload"]["production_id"]
            c.execute("INSERT INTO ai_usage (production_id, provider, model, task, input_tokens, output_tokens, seconds, cost_usd) "
                      "VALUES (%s,%s,%s,%s,%s,%s,%s,0)", (pid, u.provider, u.model, u.task, u.input_tokens, u.output_tokens, round(u.seconds, 2)))
        return {"ok": True}

    @api.post("/jobs/{job_id}/storyboard")
    def storyboard(job_id: int, b: Storyboard):
        with pool.connection() as c:
            job = owned(c, job_id, b.worker)
            pid = job["payload"]["production_id"]
            status = c.execute("SELECT status FROM productions WHERE id=%s FOR UPDATE", (pid,)).fetchone()[0]
            if job["kind"] != "curated_storyboard" or status != "storyboard":
                raise HTTPException(409, f"production is {status}, not waiting for a storyboard")
            try:
                result = curated_stages.apply_storyboard(c, pid, b.reply)
            except (ValueError, KeyError, TypeError) as e:
                c.rollback()
                raise HTTPException(422, f"{type(e).__name__}: {e}")
        finish(job, True, result=result, worker=b.worker)
        return result

    def complete(job_id, worker, sha256, nas_path, encoder, data):
        if hashlib.sha256(data).hexdigest() != sha256:
            raise HTTPException(422, "upload does not match its sha256")
        with pool.connection() as c:
            done = c.execute("SELECT result FROM jobs WHERE id=%s AND status='done' AND worker=%s", (job_id, worker)).fetchone()
            if done and done[0].get("sha256") == sha256:
                return done[0]  # the worker retried after losing our reply
            job = owned(c, job_id, worker)
            pid = job["payload"]["production_id"]
            status = c.execute("SELECT status FROM productions WHERE id=%s FOR UPDATE", (pid,)).fetchone()[0]
            if status != "rendering":
                raise HTTPException(409, f"production is {status}, not rendering")
            _, version = save_artifact(c, pid, "render", "renders/final-v{v}.mp4", data,
                                       {"renderer": worker, "encoder": encoder, "nas_path": nas_path})
            c.execute("UPDATE productions SET visuals='blender' WHERE id=%s", (pid,))   # also when it passed the assets stage before stock footage ended
            set_status(c, pid, "video_qa", {"render_version": version})
        result = {"production_id": pid, "version": version, "sha256": sha256, "mb": round(len(data) / 1e6, 1)}
        finish(job, True, result=result, worker=worker)
        return result

    @api.put("/jobs/{job_id}/output")
    async def output(job_id: int, worker: str, sha256: str, request: Request, nas_path: str = "", encoder: str = ""):
        if int(request.headers.get("content-length") or MAX_UPLOAD + 1) > MAX_UPLOAD:
            raise HTTPException(413, "upload too large or length unknown")
        return await run_in_threadpool(complete, job_id, worker, sha256, nas_path[:500], encoder[:50], await request.body())

    return api
