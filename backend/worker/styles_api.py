"""Styles made from a reference video, from the dashboard. Same rules as the CLI (scripts/style_from_reference.py):
the person confirms they may analyse the video, only numbers are kept, a draft is not usable until it is approved with tags
and a one-line description. Drafts and approved styles live in style_registry.write_dir() (a persistent volume)."""
import json, re
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

import style_registry
from curated import event
from render import no_dashes

ID = re.compile(r"^ref-[0-9]{8}-[0-9]{6}$")
TAG = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")


class ReferenceIn(BaseModel):
    url: str = Field(min_length=8, max_length=500, pattern=r"^https?://\S+$")
    rights: bool            # "I may analyse this video": the same confirmation the CLI asks for
    actor: str = Field(min_length=1, max_length=100)


class ApproveIn(BaseModel):
    tags: list[str] = Field(min_length=1, max_length=6)
    suits: str = Field(min_length=10, max_length=200)   # one line: which topics this look suits
    actor: str = Field(min_length=1, max_length=100)


MAX_FILE = 150 * 1024 * 1024
CHUNK = 8 * 1024 * 1024
EXT = (".mp4", ".mov", ".webm", ".mkv")


class FileIn(BaseModel):
    name: str = Field(min_length=1, max_length=300)
    size: int = Field(ge=1, le=MAX_FILE)
    rights: bool            # "I may analyse this video", as for a link
    actor: str = Field(min_length=1, max_length=100)


def probe_duration(url):
    """Length of the video in seconds, before anything is downloaded."""
    import subprocess
    out = subprocess.run(["yt-dlp", "--ignore-config", "--no-cache-dir", "--no-playlist", "--skip-download", "--print", "%(duration)s", "--", url],
                         capture_output=True, text=True, timeout=120)
    try:
        return float(out.stdout.strip().splitlines()[-1])
    except (ValueError, IndexError):
        raise RuntimeError("could not read the video: " + (out.stderr.strip()[-250:] or "no details"))


def run_reference(payload):
    """Job handler. The download happens here; the video is only ever decoded in the sandbox (no network, no database),
    and only the numbers come back. Rights were confirmed when it was requested. Raises RuntimeError with the reason."""
    import shutil, subprocess
    from collections import Counter
    import llm
    import sandbox
    import style_from_reference as sfr
    style_id, url = payload["style_id"], payload.get("url", "an uploaded file")
    if not ID.match(style_id) or style_registry.folder_of(style_id).exists():
        raise RuntimeError(f"{style_id} already exists or is not a valid id")
    folder = sandbox.DIR / style_id
    if not payload.get("file"):
        length = probe_duration(url)
        if length > sandbox.MAX_REFERENCE_S:
            raise RuntimeError(f"the video is {length:.0f} s long; the limit is {sandbox.MAX_REFERENCE_S} s")
        folder.mkdir(parents=True)
    keep = False
    try:
        if not payload.get("file"):  # an uploaded file is already at folder/input
            try:
                got = sfr.download(url, folder, ["--match-filter", f"duration<={sandbox.MAX_REFERENCE_S}"])
            except (subprocess.CalledProcessError, SystemExit) as e:
                raise RuntimeError("download failed: " + (getattr(e, "stderr", b"") or str(e).encode()).decode(errors="replace")[-300:])
            got.rename(folder / "input")
        try:
            a = sandbox.call(folder, 0, op="style_analysis")["analysis"]
        except sandbox.Rejected as e:
            raise RuntimeError(str(e))
        a["transitions"], a["motion"] = Counter(a["transitions"]), Counter(a["motion"])
        def _llm_style(system, prompt, schema):
            from production import db
            with db() as c:
                text, _ = llm.complete(c, "writer", [{"role": "system", "content": system}, {"role": "user", "content": prompt}],
                                       max_tokens=900, task="style_draft", schema=schema)
                return text
        sfr.write_draft(style_id, re.sub("[\u2014\u2013]", "-", url), a, llm_fn=_llm_style)
    except llm.BudgetWait:
        keep = bool(payload.get("file"))  # an upload cannot be fetched again when the job comes back
        raise
    finally:
        if not keep:
            shutil.rmtree(folder, ignore_errors=True)  # the video dies here; only numbers go on
    return {"style_id": style_id}


def drafts():
    out = []
    for folder in sorted(style_registry.write_dir().glob("ref-*"), reverse=True):
        if (folder / "DRAFT").is_file() and (folder / "style.json").is_file():
            out.append({"id": folder.name, "analysis": (folder / "reference" / "analysis.md").read_text(),
                        "style": {k: v for k, v in json.loads((folder / "style.json").read_text()).items() if k in ("pacing", "shot_length_s", "palette", "transitions", "camera_moves")}})
    return out


def approve(sfr, style_id, tags, suits):
    """Fill the SKILL.md placeholders the CLI makes you edit by hand, then register the style."""
    skill = style_registry.write_dir() / style_id / "SKILL.md"
    if not ID.match(style_id) or not skill.is_file():
        raise ValueError("no such draft")
    suits = no_dashes(" ".join(suits.split()))
    text = skill.read_text().replace("DRAFT. Say in one line which topics this look suits.", suits).replace("- TODO: fill in before approving.", f"- {suits}")
    skill.write_text(text)
    try:
        sfr.approve(style_id, tags)
    except SystemExit as e:
        raise ValueError(str(e))


def router(pool, auth, enqueue, job_in):
    api = APIRouter(dependencies=[Depends(auth)])

    @api.post("/styles/reference", status_code=201)
    def request(b: ReferenceIn):
        if not b.rights:
            raise HTTPException(422, "confirm you may analyse this video")
        style_id = f"ref-{datetime.now():%Y%m%d-%H%M%S}"
        with pool.connection() as c:
            event(c, b.actor, "style", style_id, "style_reference_requested", {"url": b.url, "rights_confirmed": True})
        enqueue(job_in(kind="style_reference", payload={"url": b.url, "style_id": style_id}, max_attempts=1, timeout_s=1800, idempotency_key=style_id))
        return {"style_id": style_id}

    @api.post("/styles/reference-file", status_code=201)
    def start_file(b: FileIn):
        """Step 1 of an upload: the file arrives in chunks into the sandbox's scratch folder, then /finish starts the analysis."""
        import time
        import sandbox
        if not b.rights:
            raise HTTPException(422, "confirm you may analyse this video")
        if not b.name.lower().endswith(EXT):
            raise HTTPException(422, f"use a {', '.join(EXT)} file")
        for old in sandbox.DIR.glob("ref-*"):   # abandoned uploads (never finished) older than a day
            if not (old / "request.json").exists() and time.time() - old.stat().st_mtime > 86400:
                import shutil
                shutil.rmtree(old, ignore_errors=True)
        style_id = f"ref-{datetime.now():%Y%m%d-%H%M%S}"
        folder = sandbox.DIR / style_id
        folder.mkdir(parents=True)
        (folder / "meta.json").write_text(json.dumps({"size": b.size}))
        (folder / "input").write_bytes(b"")
        with pool.connection() as c:
            event(c, b.actor, "style", style_id, "style_reference_requested", {"file": b.name[:120], "rights_confirmed": True})
        return {"style_id": style_id, "chunk": CHUNK}

    @api.put("/styles/reference-file/{style_id}")
    async def chunk(style_id: str, offset: int, request: Request):
        import sandbox
        folder = sandbox.DIR / style_id
        if not ID.match(style_id) or not (folder / "meta.json").is_file() or (folder / "request.json").exists():
            raise HTTPException(409, "no such upload")
        if int(request.headers.get("content-length") or CHUNK + 1) > CHUNK + 1024:
            raise HTTPException(413, "chunk too large or length unknown")
        data, path = await request.body(), folder / "input"
        have = path.stat().st_size
        if offset != have:
            raise HTTPException(409, f"expected offset {have}")
        if have + len(data) > json.loads((folder / "meta.json").read_text())["size"]:
            raise HTTPException(413, "more data than announced")
        with path.open("ab") as f:
            f.write(data)
        return {"offset": have + len(data)}

    @api.post("/styles/reference-file/{style_id}/finish")
    def finish_file(style_id: str):
        import sandbox
        folder = sandbox.DIR / style_id
        if not ID.match(style_id) or not (folder / "meta.json").is_file():
            raise HTTPException(409, "no such upload")
        if (folder / "input").stat().st_size != json.loads((folder / "meta.json").read_text())["size"]:
            raise HTTPException(409, "the upload is incomplete")
        enqueue(job_in(kind="style_reference", payload={"style_id": style_id, "file": True}, max_attempts=1, timeout_s=1800, idempotency_key=style_id))
        return {"style_id": style_id}

    @api.get("/styles/drafts")
    def listing():
        with pool.connection() as c:
            jobs = c.execute("SELECT id, status, payload->>'url', payload->>'style_id', error, created_at FROM jobs WHERE kind='style_reference' "
                             "ORDER BY id DESC LIMIT 8").fetchall()
        return {"drafts": drafts(), "jobs": [dict(zip(["id", "status", "url", "style_id", "error", "created_at"], j)) for j in jobs]}

    @api.post("/styles/{style_id}/approve")
    def approve_it(style_id: str, b: ApproveIn):
        import style_from_reference as sfr
        if not all(TAG.match(t) and 2 <= len(t) <= 24 for t in b.tags):
            raise HTTPException(422, "tags are lowercase words, 2 to 24 characters")
        try:
            approve(sfr, style_id, b.tags, b.suits)
        except ValueError as e:
            raise HTTPException(409, str(e))
        with pool.connection() as c:
            event(c, b.actor, "style", style_id, "style_approved", {"tags": b.tags})
        return {"style_id": style_id}

    @api.post("/styles/{style_id}/discard")
    def discard(style_id: str, b: dict):
        import shutil
        folder = style_registry.write_dir() / style_id
        if not ID.match(style_id) or not (folder / "DRAFT").is_file():
            raise HTTPException(409, "no such draft")
        shutil.rmtree(folder)
        with pool.connection() as c:
            event(c, str(b.get("actor", "unknown"))[:100], "style", style_id, "style_discarded")
        return {"style_id": style_id}

    return api
