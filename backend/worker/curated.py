"""Curated uploads and niches: chunked upload -> NAS curated/inbox -> pick a niche -> production.

Nothing in the NAS curated folders is ever overwritten or deleted: files are written under new names and only
moved (renamed) once, from inbox/ to <niche-slug>/<upload-id>/.
"""
import hashlib, json, logging, os, re, secrets, shutil, threading
from datetime import date
from pathlib import Path

from psycopg.types.json import Jsonb

import accounts
import captions
import style_registry
from production import WORK, db, save_artifact, script_qa, set_status
from render import LONG

log = logging.getLogger("fphouse")
ROOT = Path(os.environ.get("CURATED_DIR", "/curated"))   # the NAS curated/ folder; never created by us: it is a mount
KINDS = {".mp4": "video", ".mov": "video", ".txt": "script"}
MAX_SCRIPT_BYTES = 20_000


class Refused(Exception):
    def __init__(self, message, status=422, **extra):
        super().__init__(message)
        self.status, self.extra = status, extra


def event(c, actor, entity, entity_id, action, detail=None):
    c.execute("INSERT INTO events (actor, entity, entity_id, action, detail) VALUES (%s,%s,%s,%s,%s)",
              (actor, entity, str(entity_id), action, Jsonb(detail or {})))


def root():
    if not (ROOT / "inbox").is_dir():  # an unmounted mountpoint is an empty folder: never write uploads to local disk
        raise Refused("the NAS curated folder is not mounted", 503)
    return ROOT


def config(c):
    return c.execute("SELECT value FROM settings WHERE key='curated'").fetchone()[0]


def safe_name(name):
    name = re.sub(r"[^A-Za-z0-9._ -]", "_", Path(str(name).replace("\\", "/")).name).strip(" .")
    stem, ext = os.path.splitext(name)
    return f"{stem[:80] or 'upload'}{ext.lower()}"


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def new_id():
    return f"U-{date.today():%Y%m%d}-{secrets.token_hex(4)}"


def part_path(upload_id):
    return WORK / "uploads" / f"{upload_id}.part"


def duplicate_of(c, sha, but=""):
    row = c.execute("SELECT id FROM uploads WHERE sha256=%s AND status IN ('inbox','assigned') AND id<>%s", (sha, but)).fetchone()
    return row[0] if row else None


def check_file(c, name, size):
    kind = KINDS.get(os.path.splitext(name)[1].lower())
    if not kind:
        raise Refused("only .mp4, .mov and .txt files are accepted", 415)
    limit = MAX_SCRIPT_BYTES if kind == "script" else config(c)["max_mb"] * 1024 * 1024
    if size <= 0:
        raise Refused("the file is empty")
    if size > limit:
        raise Refused(f"the file is too large (limit {limit // 1024 // 1024 or limit // 1000} {'MB' if limit >= 1 << 20 else 'KB'})", 413)
    return kind


# ---------- chunked upload ----------

def create_upload(c, name, size, sha, actor):
    name, sha = safe_name(name), str(sha).lower()
    if not re.fullmatch(r"[0-9a-f]{64}", sha):
        raise Refused("sha256 is missing")
    kind = check_file(c, name, size)
    root()
    if dup := duplicate_of(c, sha):
        raise Refused(f"this file was already uploaded ({dup})", 409)
    row = c.execute("SELECT id FROM uploads WHERE sha256=%s AND size=%s AND status='receiving' ORDER BY created_at DESC LIMIT 1",
                    (sha, size)).fetchone()
    uid = row[0] if row else new_id()
    if not row:
        c.execute("INSERT INTO uploads (id, name, kind, size, sha256, status, actor) VALUES (%s,%s,%s,%s,%s,'receiving',%s)",
                  (uid, name, kind, size, sha, actor))
        event(c, actor, "upload", uid, "upload_started", {"file": name, "sha256": sha, "niche": None})
    part = part_path(uid)
    return {"id": uid, "offset": part.stat().st_size if part.exists() else 0, "chunk": config(c)["chunk_mb"] * 1024 * 1024}


_finalizing = set()  # one API process


def add_chunk(c, uid, offset, data):
    """Append one chunk. Only the next offset is accepted, so a resumed or repeated chunk can't corrupt the file."""
    row = c.execute("SELECT name, size, sha256, status, actor FROM uploads WHERE id=%s FOR UPDATE", (uid,)).fetchone()
    if not row:
        raise Refused("no such upload", 404)
    name, size, sha, status, actor = row
    if status != "receiving":
        return {"id": uid, "offset": size, "status": status}  # the client lost our last reply
    part = part_path(uid)
    part.parent.mkdir(parents=True, exist_ok=True)
    have = part.stat().st_size if part.exists() else 0
    if offset != have:
        raise Refused("wrong offset", 409, offset=have)
    if len(data) > config(c)["chunk_mb"] * 1024 * 1024 or have + len(data) > size:
        raise Refused("chunk too large", 413)
    with open(part, "ab") as f:
        f.write(data)
    if have + len(data) < size:
        return {"id": uid, "offset": have + len(data), "status": "receiving"}
    if uid in _finalizing:
        raise Refused("still checking this file", 503)
    _finalizing.add(uid)
    try:
        return finalize(c, uid, name, size, sha, actor)
    finally:
        _finalizing.discard(uid)


def finalize(c, uid, name, size, sha, actor):
    part = part_path(uid)
    if sha256_file(part) != sha:
        part.unlink()
        c.execute("UPDATE uploads SET status='refused', note='sha256 did not match' WHERE id=%s", (uid,))
        c.commit()
        raise Refused("the uploaded file does not match its sha256; upload it again")
    if dup := duplicate_of(c, sha, uid):
        part.unlink()
        c.execute("UPDATE uploads SET status='duplicate', note=%s WHERE id=%s", (f"same file as {dup}", uid))
        c.commit()
        raise Refused(f"this file was already uploaded ({dup})", 409)
    rel = f"inbox/{uid}/{name}"
    dest = root() / rel
    c.execute("UPDATE uploads SET path=%s WHERE id=%s", (rel, uid))
    c.commit()  # the scanner skips any path that has a row, so it can't register this copy twice
    if not dest.exists():
        dest.parent.mkdir(parents=True, exist_ok=True)
        tmp = dest.with_name(f".{dest.name}.part")
        shutil.copyfile(part, tmp)
        if sha256_file(tmp) != sha:
            raise Refused("the NAS copy does not match; try again", 503)
        os.replace(tmp, dest)
    elif sha256_file(dest) != sha:
        raise Refused("a different file is already there; nothing was overwritten", 409)
    c.execute("UPDATE uploads SET status='inbox' WHERE id=%s", (uid,))
    event(c, actor, "upload", uid, "upload_registered", {"file": name, "sha256": sha, "niche": None, "via": "dashboard"})
    part.unlink()
    return {"id": uid, "offset": size, "status": "inbox"}


# ---------- files copied to the NAS by hand ----------

_sizes = {}  # path -> size seen on the previous tick; a file is registered once it stops growing


def scan(c):
    inbox = ROOT / "inbox"
    if not inbox.is_dir():
        return []
    known = {r[0] for r in c.execute("SELECT path FROM uploads WHERE path IS NOT NULL AND status<>'assigned'")}
    max_bytes = config(c)["max_mb"] * 1024 * 1024
    found = []
    for path in sorted(inbox.rglob("*")):
        rel = path.relative_to(ROOT).as_posix()
        if rel in known or path.is_symlink() or not path.is_file() or any(p.startswith(".") for p in Path(rel).parts) or path.suffix == ".part":
            continue
        size = path.stat().st_size
        if _sizes.get(rel) != size:
            _sizes[rel] = size
            continue
        del _sizes[rel]
        uid, kind = new_id(), KINDS.get(path.suffix.lower())
        sha, status, note = "", "refused", None
        if not kind:
            note = "only .mp4, .mov and .txt files are accepted"
        elif not 0 < size <= (MAX_SCRIPT_BYTES if kind == "script" else max_bytes):
            note = "empty or too large"
        else:
            sha = sha256_file(path)
            dup = duplicate_of(c, sha)
            status, note = ("duplicate", f"same file as {dup}") if dup else ("inbox", None)
        c.execute("INSERT INTO uploads (id, name, kind, size, sha256, status, path, actor, note) VALUES (%s,%s,%s,%s,%s,%s,%s,'nas-scanner',%s)",
                  (uid, path.name[:200], kind or "video", size, sha, status, rel, note))
        event(c, "nas-scanner", "upload", uid, "upload_registered" if status == "inbox" else "upload_refused",
              {"file": path.name, "sha256": sha, "niche": None, "via": "nas", "note": note})
        c.commit()
        found.append((uid, status))
    return found


def mark_connected(c):
    """An account stays pending until its OAuth token file has been imported (scripts/youtube_auth.py)."""
    for aid, ref in c.execute("SELECT id, credential_ref FROM platform_accounts WHERE connected_at IS NULL AND removed_at IS NULL AND platform<>'dryrun'").fetchall():
        if accounts.connected(ref):
            data = json.loads((accounts.SECRETS / f"{ref}.json").read_text())
            c.execute("UPDATE platform_accounts SET connected_at=now(), external_id=coalesce(%s, external_id), settings = settings || %s::jsonb "
                      "WHERE id=%s", (data.get("channel_id"), json.dumps({"channel_title": data.get("channel_title")}), aid))
            event(c, "feeder", "platform_account", aid, "account_connected", {"title": data.get("channel_title")})


_tick = threading.Lock()


def tick():
    """One feeder tick. In its own thread: a NAS hiccup must never stall the pipeline."""
    if not _tick.acquire(blocking=False):
        return
    try:
        with db() as c:
            mark_connected(c)
            c.commit()
            for uid, status in scan(c):
                log.info("curated scanner: %s %s", uid, status)
    except Exception:
        log.exception("curated tick failed")
    finally:
        _tick.release()


# ---------- assignment ----------

def script_checks(c, text):
    """The deterministic checks only: there is no fact sheet, so numbers are not traced."""
    cfg = c.execute("SELECT value FROM settings WHERE key='content'").fetchone()[0]
    _, checks, _ = script_qa(text, {"numbers": []}, cfg, 0)
    out = {k: checks[k] for k in ("length", "no_markup", "no_banned_phrases", "short_hook")}
    out["no_dashes"] = not re.search("[—–]", text)
    return out, cfg["short"]


def inbox(c):
    cols = ["id", "name", "kind", "size", "status", "note", "channel_id", "production_id", "actor", "created_at"]
    rows = c.execute(f"SELECT {', '.join(cols)} FROM uploads WHERE status<>'receiving' ORDER BY (status='inbox') DESC, created_at DESC LIMIT 100")
    return [dict(zip(cols, r)) for r in rows.fetchall()]


def discard(c, uid, actor):
    """Throw away an unsuitable inbox file. The row stays (status refused) so the NAS scan never re-registers it."""
    row = c.execute("SELECT status, path FROM uploads WHERE id=%s FOR UPDATE", (uid,)).fetchone()
    if not row:
        raise Refused("no such upload", 404)
    if row[0] != "inbox":
        raise Refused(f"this item is {row[0]}, not waiting in the Inbox", 409)
    if row[1]:
        (root() / row[1]).unlink(missing_ok=True)
    c.execute("UPDATE uploads SET status='refused', note='discarded: not suitable' WHERE id=%s", (uid,))
    event(c, actor, "upload", uid, "upload_discarded", {})
    return {"ok": True}


def assign(c, uid, channel_id, actor):
    row = c.execute("SELECT name, kind, size, sha256, status, path FROM uploads WHERE id=%s FOR UPDATE", (uid,)).fetchone()
    if not row:
        raise Refused("no such upload", 404)
    name, kind, size, sha, status, rel = row
    if status != "inbox":
        raise Refused(f"this item is {status}, not waiting in the Inbox", 409)
    niche = c.execute("SELECT slug, status, default_style FROM niches WHERE id=%s", (channel_id,)).fetchone()
    if not niche:
        raise Refused("unknown niche", 404)
    slug, niche_status, style = niche
    if niche_status == "paused":
        raise Refused("this niche is paused: resume it before starting a production", 409)
    src = root() / rel
    if not src.is_file() or sha256_file(src) != sha:
        raise Refused("the file in the Inbox is missing or has changed", 409)

    if kind == "video":
        floor = c.execute("SELECT (value->>'local_min_free_gb')::numeric FROM settings WHERE key='ops'").fetchone()[0]
        if shutil.disk_usage(WORK if WORK.exists() else "/").free / 1e9 < float(floor):
            raise Refused(f"the server has less than {floor} GB free: review or reject waiting videos first", 507)

    text = None
    if kind == "script":
        try:
            text = " ".join(src.read_text(encoding="utf-8-sig").split())
        except UnicodeDecodeError:
            raise Refused("the script is not a UTF-8 text file")
        checks, short = script_checks(c, text)
        if failed := [k.replace("_", " ") for k, ok in checks.items() if not ok]:
            raise Refused(f"script checks failed: {', '.join(failed)} ({len(text.split())} words; "
                          f"{short['min_words']} to {short['max_words']} allowed). Fix the file and upload it again.")

    today = date.today()
    pid = f"P-{today:%Y-%m}-{c.execute('SELECT nextval(%s)', ('production_seq',)).fetchone()[0]:04d}"
    title = " ".join(os.path.splitext(name)[0].replace("_", " ").split())[:100] or uid
    # topics are required by the pipeline; qa.passed=false keeps this one out of automatic production
    tid = c.execute("INSERT INTO topics (channel_id, title, normalized, status, qa) VALUES (%s,%s,%s,'used',%s) RETURNING id",
                    (channel_id, title, f"curated {uid}".lower(), Jsonb({"passed": False, "curated": True}))).fetchone()[0]
    style = style if style in style_registry.find() else "vox-explainer"
    c.execute("INSERT INTO productions (id, channel_id, topic_id, format, template, voice_speed, status, storage_path, style, source) "
              "VALUES (%s,%s,%s,%s,'curated',1.0,%s,%s,%s,%s)",
              (pid, channel_id, tid, LONG if kind == "video" else "short-9x16", "ingest" if kind == "video" else "storyboard",
               str(WORK / "projects" / f"{today:%Y}" / f"{today:%m}" / pid), style, kind))
    if text:
        save_artifact(c, pid, "script", "script/script-v{v}.txt", text,
                      {"text": text, "words": len(text.split()), "human_supplied": True, "qa": checks})
    new_rel = f"{slug}/{uid}/{Path(rel).name}"
    dest = ROOT / new_rel
    if dest.exists():
        raise Refused(f"{new_rel} already exists; nothing was overwritten", 409)
    detail = {"file": name, "niche": slug, "sha256": sha, "upload_id": uid}
    c.execute("UPDATE uploads SET status='assigned', channel_id=%s, production_id=%s, path=%s WHERE id=%s", (channel_id, pid, new_rel, uid))
    event(c, actor, "upload", uid, "upload_assigned", {**detail, "production_id": pid})
    set_status(c, pid, "ingest" if kind == "video" else "storyboard", detail)
    dest.parent.mkdir(parents=True, exist_ok=True)
    os.rename(src, dest)  # last: if the move fails, the database changes roll back
    return {"production_id": pid, "niche": slug}


# ---------- niches ----------

def slugify(name):
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:40]


def check_style(style):
    if style not in style_registry.find():
        raise Refused(f"unknown style {style!r}")


# Owner's two favourites first; each new channel takes the least-used voice so channels sound different.
VOICES = ("am_michael", "af_heart", "am_adam", "bm_george", "bm_lewis", "af_bella", "bf_emma")


def create_niche(c, name, description, default_style, language, actor):
    name, slug = " ".join(name.split()), slugify(name)
    check_style(default_style)
    if not slug or slug == "inbox":
        raise Refused("choose another name")
    if c.execute("SELECT 1 FROM niches WHERE slug=%s OR lower(name)=lower(%s)", (slug, name)).fetchone():
        raise Refused("a niche with that name exists", 409)
    c.execute("SELECT pg_advisory_xact_lock(43)")
    n = c.execute("SELECT coalesce(max(substring(id from '^CH(\\d+)$')::int), 0) + 1 FROM channels").fetchone()[0]
    cid = f"CH{n:02d}"
    p = style_registry.load(default_style)["palette"]
    strategy = {"style": default_style, "timezone": "Asia/Manila", "publish_times": ["09:00", "12:00", "15:00", "18:00", "21:00"],
                "brand": {"bg1": p["bg"], "bg2": p["secondary"], "text": p["text"], "accent": p["accent"]}}
    used = [r[0] for r in c.execute("SELECT voice_profile->>'voice' FROM channels").fetchall()]
    voice = min(VOICES, key=used.count)
    # No research sources, so the automatic pipeline leaves a manual niche alone: it only gets curated uploads.
    c.execute("INSERT INTO channels (id, name, niche, status, strategy, voice_profile, slug, description, language) "
              "VALUES (%s,%s,%s,'active',%s,%s,%s,%s,%s)",
              (cid, name, slug, Jsonb(strategy), Jsonb({"engine": "kokoro", "speed": 1.0, "voice": voice}), slug, description, language))
    event(c, actor, "niche", cid, "niche_created", {"name": name, "slug": slug})
    return {"id": cid, "slug": slug}


def update_niche(c, cid, actor, name=None, description=None, default_style=None, language=None, status=None, caption_rules=None):
    if not c.execute("SELECT 1 FROM channels WHERE id=%s FOR UPDATE", (cid,)).fetchone():
        raise Refused("unknown niche", 404)
    if name is not None:
        name = " ".join(name.split())
        if not name or c.execute("SELECT 1 FROM channels WHERE lower(name)=lower(%s) AND id<>%s", (name, cid)).fetchone():
            raise Refused("choose another name", 409)
        c.execute("UPDATE channels SET name=%s WHERE id=%s", (name, cid))  # the slug (and NAS folder) stays
    if default_style is not None:
        check_style(default_style)
        c.execute("UPDATE channels SET strategy = strategy || %s::jsonb WHERE id=%s", (json.dumps({"style": default_style}), cid))
    for column, value in (("description", description), ("language", language)):
        if value is not None:
            c.execute(f"UPDATE channels SET {column}=%s WHERE id=%s", (value, cid))
    if caption_rules is not None:
        try:
            rules = captions.check(caption_rules)
        except ValueError as e:
            raise Refused(str(e))
        c.execute("UPDATE channels SET strategy = strategy || %s::jsonb WHERE id=%s", (json.dumps({"caption_rules": rules}), cid))
    if status is not None:
        c.execute("UPDATE channels SET status=%s, pause_reason=%s WHERE id=%s",
                  (status, "paused from the Niches page" if status == "paused" else None, cid))
    event(c, actor, "niche", cid, "niche_updated",
          {k: v for k, v in dict(name=name, default_style=default_style, language=language, status=status, caption_rules=caption_rules).items() if v is not None})
    return {"id": cid}


def niches(c):
    """One read for the Niches and Portfolio pages: settings, accounts and the five most viewed uploads per niche."""
    cols = ["id", "name", "slug", "description", "default_style", "language", "status", "caption_rules"]
    out = [dict(zip(cols, r)) for r in c.execute(
        "SELECT n.id, n.name, n.slug, n.description, n.default_style, n.language, ch.status, ch.strategy->'caption_rules' FROM niches n "
        "JOIN channels ch ON ch.id=n.id ORDER BY n.id").fetchall()]
    accs = c.execute("SELECT id, channel_id, platform, label, credential_ref, enabled, connected_at, settings->>'channel_title' "
                     "FROM platform_accounts WHERE removed_at IS NULL ORDER BY platform, id").fetchall()
    videos = c.execute(
        "SELECT p.channel_id, coalesce(pu.detail->>'title', t.title), pu.url, pa.platform, "
        "extract(day FROM now() - coalesce(pu.published_at, pu.scheduled_for))::int, ms.views, ms.age_bucket "
        "FROM publications pu JOIN platform_accounts pa ON pa.id=pu.platform_account_id "
        "JOIN productions p ON p.id=pu.production_id JOIN topics t ON t.id=p.topic_id "
        "LEFT JOIN LATERAL (SELECT (metrics->>'views')::numeric AS views, age_bucket FROM metrics_snapshots "
        "  WHERE publication_id=pu.id ORDER BY collected_at DESC LIMIT 1) ms ON true "
        "WHERE pu.status='published' AND pa.platform<>'dryrun' ORDER BY ms.views DESC NULLS LAST, pu.published_at DESC").fetchall()
    for n in out:
        n["accounts"] = [{"id": a[0], "platform": a[2], "handle": a[3] or a[7], "credential_ref": a[4], "enabled": a[5],
                          "status": "active" if a[5] else "connected" if a[2] == "dryrun" or a[6] else "pending"}
                         for a in accs if a[1] == n["id"]]
        mine = [dict(zip(["title", "url", "platform", "days", "views", "bucket"], v[1:])) for v in videos if v[0] == n["id"]]
        n["uploaded"], n["top"] = len(mine), [{**v, "views": None if v["views"] is None else int(v["views"])} for v in mine[:5]]
    return {"niches": out, "styles": style_registry.find()}
