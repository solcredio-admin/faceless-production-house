"""Phase 6: scheduling and publishing through independent platform adapters.

schedule:  approved production -> one publication per enabled account, in the channel's next free slot
publish:   due publication -> hash check against the approval -> adapter.upload
verify:    uploaded publication -> adapter.verify -> published (or failed with the platform's reason)

Rules: nothing publishes without an approval row whose render + metadata hashes still match (approval is
invalidated if either file changed); one publication per (production, account) at the DB level; adapters are
independent so a TikTok outage can't block YouTube. 'dryrun' exercises the whole path without a platform.
"""
import json, os, urllib.parse, urllib.request, subprocess
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from psycopg.types.json import Jsonb

from notifications import notify_video_uploaded
from production import db, latest

SECRETS = os.environ.get("SECRETS_DIR", "/secrets")
DEFAULT_PUBLISH_TIMES = ["09:00", "12:00", "15:00", "18:00", "21:00"]
MAX_DAILY_PUBLICATIONS = 5


# ---------- scheduling (pure part is unit-tested) ----------

def next_slot(now, times, tz, taken, per_day, lead_min=30):
    """Earliest configured local slot after now+lead, respecting a 1–5 post daily quota."""
    if not 1 <= per_day <= MAX_DAILY_PUBLICATIONS:
        raise ValueError(f"daily quota must be between 1 and {MAX_DAILY_PUBLICATIONS}")
    zone = ZoneInfo(tz)
    local = now.astimezone(zone)
    taken_days = {}
    for t in taken:
        d = t.astimezone(zone).date()
        taken_days[d] = taken_days.get(d, 0) + 1
    taken_set = {t.astimezone(zone).replace(second=0, microsecond=0) for t in taken}
    for day in range(0, 120):
        date = (local + timedelta(days=day)).date()
        if taken_days.get(date, 0) >= per_day:
            continue
        for hhmm in sorted(set(times)):
            h, m = map(int, hhmm.split(":"))
            slot = datetime(date.year, date.month, date.day, h, m, tzinfo=zone)
            if slot >= local + timedelta(minutes=lead_min) and slot not in taken_set:
                return slot
    raise RuntimeError("no free publishing slot in the next 120 days")


def slot_problems(now, when, taken, lead_min=30, gap_min=30):
    """Why a reviewer-chosen publish time is unsafe (empty list = fine): in the past, inside the lead, or too close to another post."""
    out = []
    if when < now + timedelta(minutes=lead_min):
        out.append(f"must be at least {lead_min} minutes from now")
    if any(abs((when - t).total_seconds()) < gap_min * 60 for t in taken):
        out.append(f"another post is within {gap_min} minutes")
    return out


def taken_slots(c, channel_id):
    """Times already used by this channel's accounts."""
    return [t for (t,) in c.execute("SELECT scheduled_for FROM publications pu JOIN platform_accounts a ON a.id=pu.platform_account_id "
                                    "WHERE a.channel_id=%s AND pu.status NOT IN ('failed','removed','blocked')", (channel_id,))]


def preflight(c, pid, when=None):
    """What the reviewer should know before approving: the channel's next free slot and, for a chosen time, what is wrong with it."""
    row = c.execute("SELECT p.channel_id, ch.strategy, ch.daily_quota FROM productions p JOIN channels ch ON ch.id=p.channel_id WHERE p.id=%s", (pid,)).fetchone()
    if not row:
        return None
    ch, strat, quota = row
    now, taken = datetime.now(ZoneInfo("UTC")), taken_slots(c, ch)
    tz = strat.get("timezone", "Asia/Manila")
    try:
        slot = next_slot(now, strat.get("publish_times", DEFAULT_PUBLISH_TIMES), tz, taken, quota or 1).isoformat()
    except (RuntimeError, ValueError):
        slot = None
    return {"timezone": tz, "next_slot": slot, "problems": slot_problems(now, when, taken) if when else []}


def schedule(payload):
    pid = payload["production_id"]
    with db() as c:
        cfg = c.execute("SELECT value FROM settings WHERE key='publishing'").fetchone()[0]
        ch, status, strat, quota, publish_at = c.execute(
            "SELECT p.channel_id, p.status, ch.strategy, ch.daily_quota, p.publish_at FROM productions p JOIN channels ch ON ch.id=p.channel_id WHERE p.id=%s",
            (pid,)).fetchone()
        if status != "approved":
            return {"skipped": f"status is {status}"}
        approval = c.execute("SELECT id FROM approvals WHERE production_id=%s AND decision='approve' ORDER BY decided_at DESC LIMIT 1", (pid,)).fetchone()
        if not approval:
            raise RuntimeError("approved status but no approval row: refusing to schedule")
        made = []
        for acc_id, platform in c.execute("SELECT id, platform FROM platform_accounts WHERE channel_id=%s AND enabled ORDER BY id", (ch,)).fetchall():
            if c.execute("SELECT 1 FROM publications WHERE production_id=%s AND platform_account_id=%s", (pid, acc_id)).fetchone():
                continue
            taken = [r[0] for r in c.execute("SELECT scheduled_for FROM publications WHERE platform_account_id=%s AND status NOT IN ('failed','removed','blocked')", (acc_id,))]
            now, lead = datetime.now(ZoneInfo("UTC")), cfg.get("min_lead_minutes", 30)
            # The reviewer's own time wins if it is still valid; otherwise fall back to the channel's slots.
            if publish_at and not slot_problems(now, publish_at, taken, lead):
                slot = publish_at
            else:
                slot = next_slot(now, strat.get("publish_times", DEFAULT_PUBLISH_TIMES), strat.get("timezone", "Asia/Manila"), taken, quota or 1, lead)
            c.execute("INSERT INTO publications (production_id, platform_account_id, approval_id, scheduled_for) VALUES (%s,%s,%s,%s)",
                      (pid, acc_id, approval[0], slot))
            made.append({"platform": platform, "slot": slot.isoformat()})
        real = [m for m in made if m["platform"] != "dryrun"]
        if real:
            c.execute("UPDATE productions SET status='scheduled', updated_at=now() WHERE id=%s", (pid,))
        return {"production_id": pid, "scheduled": made}


# ---------- adapters ----------

class NotConfigured(Exception):
    pass


def _json(req, timeout=60):
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read() or b"{}"), r.headers


class DryRun:
    """Walks the full path (hash check, upload, verify) and records what would be sent. Touches no platform."""
    name = "dryrun"

    def upload(self, video, meta, account, settings):
        return {"external_id": f"dry-{video.stem}", "url": None, "status": "processing", "sent": {"title": meta["title"], "bytes": video.stat().st_size}}

    def verify(self, external_id, account):
        return {"status": "published", "url": None}


class YouTube:
    """YouTube Data API v3: resumable upload with an OAuth refresh token per channel (scope youtube.upload)."""
    name = "youtube"

    def token(self, account):
        from accounts import app_keys
        path = f"{SECRETS}/{account['credential_ref']}.json"  # {"refresh_token": "..."}; app keys come from the Accounts page (or .env)
        keys = app_keys("youtube")
        if not (os.path.exists(path) and keys):
            raise NotConfigured(f"missing {path} or YouTube app keys: connect this account on the Accounts page")
        rt = json.load(open(path))["refresh_token"]
        body = urllib.parse.urlencode({"client_id": keys["client_id"], "client_secret": keys["client_secret"],
                                       "refresh_token": rt, "grant_type": "refresh_token"}).encode()
        try:
            return _json(urllib.request.Request("https://oauth2.googleapis.com/token", body))[0]["access_token"]
        except urllib.error.HTTPError as e:
            if e.code not in (400, 401):
                raise
            raise NotConfigured(f"YouTube sign-in for {account['credential_ref']} expired or was revoked: reconnect it on the Accounts page")

    def upload(self, video, meta, account, settings):
        tok = self.token(account)
        body = {"snippet": {"title": meta["title"][:100], "description": meta["description"][:4900],
                            "tags": [h.lstrip("#") for h in meta.get("hashtags", [])][:15], "categoryId": settings.get("category_id", "27")},
                "status": {"privacyStatus": settings.get("privacy", "private"), "selfDeclaredMadeForKids": False,
                           "containsSyntheticMedia": bool(meta.get("synthetic_media_disclosure"))}}
        init = urllib.request.Request(
            "https://www.googleapis.com/upload/youtube/v3/videos?uploadType=resumable&part=snippet,status&notifySubscribers="
            + ("true" if settings.get("notify_subscribers", True) else "false"),
            json.dumps(body).encode(), {"Authorization": f"Bearer {tok}", "Content-Type": "application/json; charset=UTF-8",
                                        "X-Upload-Content-Type": "video/mp4", "X-Upload-Content-Length": str(video.stat().st_size)})
        _, headers = _json(init)
        with video.open("rb") as body_file:  # streamed: a long-form render does not fit comfortably in memory
            put = urllib.request.Request(headers["Location"], body_file, {"Content-Type": "video/mp4", "Content-Length": str(video.stat().st_size)}, method="PUT")
            resp, _ = _json(put, timeout=1800)
        link = "watch?v=" if meta.get("format") == "long-16x9" else "shorts/"
        return {"external_id": resp["id"], "url": f"https://youtube.com/{link}{resp['id']}", "status": "processing",
                "sent": {"privacy": body["status"]["privacyStatus"], "thumbnail": self.set_thumbnail(tok, resp["id"], settings.get("thumbnail"))}}

    def set_thumbnail(self, tok, video_id, png):
        """After the upload: whatever happens here, the video is already up and must not be uploaded again."""
        if not png:
            return "none"
        try:
            jpg = subprocess.run(["ffmpeg", "-loglevel", "error", "-i", str(png), "-q:v", "3", "-f", "mjpeg", "-"],
                                 capture_output=True, check=True, timeout=60).stdout  # YouTube caps thumbnails at 2 MB
            _json(urllib.request.Request(f"https://www.googleapis.com/upload/youtube/v3/thumbnails/set?videoId={video_id}", jpg,
                                         {"Authorization": f"Bearer {tok}", "Content-Type": "image/jpeg"}))
            return "set"
        except Exception as e:  # e.g. 403 until the channel is phone-verified
            return f"skipped: {type(e).__name__} {getattr(e, 'code', '')}".strip()

    def verify(self, external_id, account):
        tok = self.token(account)
        d, _ = _json(urllib.request.Request(f"https://www.googleapis.com/youtube/v3/videos?part=status,processingDetails&id={external_id}",
                                            headers={"Authorization": f"Bearer {tok}"}))
        if not d.get("items"):
            return {"status": "failed", "reason": "video not found after upload"}
        st = d["items"][0]["status"]
        if st.get("uploadStatus") in ("rejected", "failed"):
            return {"status": "failed", "reason": st.get("rejectionReason") or st.get("failureReason")}
        if st.get("uploadStatus") == "processed":
            return {"status": "published", "url": None, "privacy": st.get("privacyStatus")}  # keep the link the upload recorded
        return {"status": "processing"}


class NotYetApproved:
    """TikTok / Instagram / Facebook: architecture ready, activation needs accounts + platform app approval."""
    def __init__(self, name, needs):
        self.name, self.needs = name, needs

    def upload(self, *a):
        raise NotConfigured(f"{self.name} adapter needs: {self.needs}")

    verify = upload


ADAPTERS = {
    "dryrun": DryRun(), "youtube": YouTube(),
    "tiktok": NotYetApproved("tiktok", "TikTok developer app with video.publish scope and a passed Content Posting API audit"),
    "instagram": NotYetApproved("instagram", "Instagram professional account + Meta app review for instagram_business_content_publish"),
    "facebook": NotYetApproved("facebook", "Facebook Page + Meta app review for the Reels Publishing API"),
}


# ---------- publish / verify ----------

def publish(payload):
    pub_id = payload["publication_id"]
    notification = None
    result = None
    with db() as c:
        row = c.execute(
            "SELECT pu.production_id, pu.status, pa.platform, pa.credential_ref, pa.settings, ap.render_sha256, ap.metadata_sha256, "
            "ch.name, pa.label, ap.reviewer FROM publications pu JOIN platform_accounts pa ON pa.id=pu.platform_account_id "
            "JOIN approvals ap ON ap.id=pu.approval_id JOIN productions p ON p.id=pu.production_id "
            "JOIN channels ch ON ch.id=p.channel_id WHERE pu.id=%s",
            (pub_id,)).fetchone()
        pid, status, platform, cred, acc_settings, r_sha, m_sha, channel_name, account_label, approver = row
        if status != "scheduled":
            return {"skipped": f"status is {status}"}
        cur = dict(c.execute("SELECT DISTINCT ON (kind) kind, sha256 FROM artifacts WHERE production_id=%s AND kind IN ('render','metadata') "
                             "ORDER BY kind, version DESC", (pid,)).fetchall())
        if cur.get("render") != r_sha or cur.get("metadata") != m_sha:
            # The approved files changed: approval is void. Back to review, never publish an unapproved version.
            c.execute("UPDATE publications SET status='blocked', error='render or metadata changed after approval' WHERE id=%s", (pub_id,))
            c.execute("UPDATE productions SET status='awaiting_review', updated_at=now() WHERE id=%s", (pid,))
            return {"blocked": "files changed after approval; sent back to review"}
        video, _ = latest(c, pid, "render")
        meta = json.loads(latest(c, pid, "metadata")[0].read_text())
        cfg = c.execute("SELECT value FROM settings WHERE key='publishing'").fetchone()[0]
        account_settings = acc_settings or {}
        settings = {**cfg.get(platform, {}), **account_settings}
        if platform == "youtube" and approver == "quality-bot" and not account_settings.get("privacy"):
            settings["privacy"] = "public"
        thumb = c.execute("SELECT path FROM artifacts WHERE production_id=%s AND kind='thumbnail' AND meta->>'render_sha256'=%s "
                          "ORDER BY version DESC LIMIT 1", (pid, r_sha)).fetchone()  # only a frame of the approved render
        if thumb:
            settings["thumbnail"] = thumb[0]
        c.execute("UPDATE publications SET status='uploading', attempts=attempts+1 WHERE id=%s", (pub_id,))
        c.commit()
        try:
            res = ADAPTERS[platform].upload(video, meta, {"credential_ref": cred}, settings)
        except NotConfigured as e:
            c.execute("UPDATE publications SET status='scheduled', error=%s WHERE id=%s", (str(e), pub_id))
            c.commit()
            raise
        except Exception as e:
            c.execute("UPDATE publications SET status='scheduled', error=%s WHERE id=%s", (str(e)[:500], pub_id))
            c.commit()
            raise
        c.execute("UPDATE publications SET status=%s, external_video_id=%s, url=%s, error=NULL, detail=%s WHERE id=%s",
                  (res["status"], res["external_id"], res.get("url"),
                   Jsonb({**res.get("sent", {}), "title": meta.get("title")}), pub_id))
        result = {"publication_id": pub_id, "platform": platform, **{k: v for k, v in res.items() if k != "sent"}}
        if platform != "dryrun" and res["status"] in ("processing", "published"):
            notification = (pid, channel_name, platform, account_label, meta.get("title"), res.get("url"))
    if notification:
        notify_video_uploaded(*notification)
    return result


def verify(payload):
    pub_id = payload["publication_id"]
    with db() as c:
        pid, platform, cred, ext = c.execute(
            "SELECT pu.production_id, pa.platform, pa.credential_ref, pu.external_video_id FROM publications pu "
            "JOIN platform_accounts pa ON pa.id=pu.platform_account_id WHERE pu.id=%s AND pu.status='processing'", (pub_id,)).fetchone()
        res = ADAPTERS[platform].verify(ext, {"credential_ref": cred})
        if res["status"] == "processing":
            return {"publication_id": pub_id, "status": "processing"}  # the feeder checks again on its next tick
        c.execute("UPDATE publications SET status=%s, url=coalesce(%s, url), published_at=CASE WHEN %s='published' THEN now() END, "
                  "error=%s WHERE id=%s", (res["status"], res.get("url"), res["status"], res.get("reason"), pub_id))
        if platform != "dryrun" and res["status"] == "published":
            left = c.execute("SELECT count(*) FROM publications pu JOIN platform_accounts pa ON pa.id=pu.platform_account_id "
                             "WHERE pu.production_id=%s AND pa.platform<>'dryrun' AND pu.status NOT IN ('published','removed')", (pid,)).fetchone()[0]
            if left == 0:
                c.execute("UPDATE productions SET status='published', updated_at=now() WHERE id=%s", (pid,))
        return {"publication_id": pub_id, **res}
