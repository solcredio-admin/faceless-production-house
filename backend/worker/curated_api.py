"""Worker API for curated uploads and niches. Only the dashboard server calls it (bearer token)."""
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

import curated
import curated_stages

MAX_BODY = 9 * 1024 * 1024  # one 8 MB chunk


class UploadIn(BaseModel):
    name: str = Field(min_length=1, max_length=300)
    size: int = Field(ge=0)
    sha256: str = Field(min_length=64, max_length=64)
    actor: str = Field(min_length=1, max_length=100)


class AssignIn(BaseModel):
    channel_id: str = Field(max_length=16)
    actor: str = Field(min_length=1, max_length=100)


class DiscardIn(BaseModel):
    actor: str = Field(min_length=1, max_length=100)


class NicheIn(BaseModel):
    name: str = Field(min_length=2, max_length=60)
    description: str = Field("", max_length=500)
    default_style: str = Field("vox-explainer", max_length=40)
    language: str = Field("en", pattern="^[a-z]{2,3}$")
    actor: str = Field(min_length=1, max_length=100)


class NichePatch(BaseModel):
    name: str | None = Field(None, min_length=2, max_length=60)
    description: str | None = Field(None, max_length=500)
    default_style: str | None = Field(None, max_length=40)
    language: str | None = Field(None, pattern="^[a-z]{2,3}$")
    status: str | None = Field(None, pattern="^(active|paused)$")
    caption_rules: dict | None = None   # {keywords, hashtags, samples}; checked by captions.check
    actor: str = Field(min_length=1, max_length=100)


class EditIn(BaseModel):
    reply: dict   # same shape as schemas/curated.schema.json; validated by curated_stages.check
    fixes: dict[str, str] = Field(default_factory=dict)   # word index -> corrected text (typos only)
    actor: str = Field(min_length=1, max_length=100)


class MetadataIn(BaseModel):
    title: str = Field(min_length=1, max_length=100)
    description: str = Field(max_length=4900)
    actor: str = Field(min_length=1, max_length=100)


def router(pool, auth):
    api = APIRouter(dependencies=[Depends(auth)])

    def call(fn):
        try:
            with pool.connection() as c:
                return fn(c)
        except curated.Refused as e:
            if e.extra:
                return JSONResponse({"detail": str(e), **e.extra}, status_code=e.status)
            raise HTTPException(e.status, str(e))
        except ValueError as e:
            raise HTTPException(409, str(e))
        except OSError as e:
            raise HTTPException(503, f"the NAS or disk failed: {e.strerror}")

    @api.post("/uploads", status_code=201)
    def create(b: UploadIn):
        return call(lambda c: curated.create_upload(c, b.name, b.size, b.sha256, b.actor))

    @api.put("/uploads/{uid}")
    async def chunk(uid: str, offset: int, request: Request):
        if int(request.headers.get("content-length") or MAX_BODY + 1) > MAX_BODY:
            raise HTTPException(413, "chunk too large or length unknown")
        data = await request.body()
        return await run_in_threadpool(call, lambda c: curated.add_chunk(c, uid, offset, data))

    @api.get("/inbox")
    def inbox():
        return call(curated.inbox)

    @api.post("/uploads/{uid}/assign")
    def assign(uid: str, b: AssignIn):
        return call(lambda c: curated.assign(c, uid, b.channel_id, b.actor))

    @api.post("/uploads/{uid}/discard")
    def discard(uid: str, b: DiscardIn):
        return call(lambda c: curated.discard(c, uid, b.actor))

    @api.get("/niches")
    def niches():
        return call(curated.niches)

    @api.post("/niches", status_code=201)
    def create_niche(b: NicheIn):
        return call(lambda c: curated.create_niche(c, b.name, b.description, b.default_style, b.language, b.actor))

    @api.patch("/niches/{cid}")
    def update_niche(cid: str, b: NichePatch):
        return call(lambda c: curated.update_niche(c, cid, **b.model_dump()))

    @api.post("/productions/{pid}/metadata")
    def metadata(pid: str, b: MetadataIn):
        return call(lambda c: curated_stages.edit_metadata(c, pid, b.title, b.description, b.actor))

    @api.get("/productions/{pid}/editor")
    def editor(pid: str):
        return call(lambda c: curated_stages.editor_state(c, pid))

    @api.post("/productions/{pid}/edit")
    def edit(pid: str, b: EditIn):
        try:
            return call(lambda c: curated_stages.edit_storyboard(c, pid, b.reply, b.actor, b.fixes))
        except (KeyError, TypeError) as e:
            raise HTTPException(422, f"{type(e).__name__}: {e}")

    return api
