"""Publishing accounts managed from the dashboard: platform app keys, per-account OAuth sign-in, refresh tokens on disk.

Secrets never go to the database or back to the browser:
  /secrets/apps/<platform>.json   {"client_id", "client_secret"}   (chmod 600)
  /secrets/<credential_ref>.json  {"refresh_token", ...}            (chmod 600)
"""
import json, os, secrets, time, urllib.parse, urllib.request
from pathlib import Path

SECRETS = Path(os.environ.get("SECRETS_DIR", "/secrets"))
ADMIN_URL = os.environ.get("ADMIN_URL", "https://fphouse.ts.solcredio.net").rstrip("/")
REDIRECT = f"{ADMIN_URL}/api/accounts/callback"
PLATFORMS = ("youtube", "tiktok", "instagram", "facebook", "dryrun")

# Platforms that can publish today. The others can be added and keyed now; uploads switch on once the platform approves the app.
PROVIDERS = {
    "youtube": {
        "ready": True,
        "auth": "https://accounts.google.com/o/oauth2/v2/auth",
        "token": "https://oauth2.googleapis.com/token",
        "scopes": ["https://www.googleapis.com/auth/youtube.upload", "https://www.googleapis.com/auth/youtube.readonly",
                   "https://www.googleapis.com/auth/yt-analytics.readonly", "https://www.googleapis.com/auth/yt-analytics-monetary.readonly"],
        "setup": "Google Cloud: enable YouTube Data API v3 and YouTube Analytics API, create an OAuth client of type Web application, "
                 "and add the redirect URI shown on this page.",
    },
    "tiktok": {
        "ready": True,
        "auth": "https://www.tiktok.com/v2/auth/authorize/",
        "token": "https://open.tiktokapis.com/v2/oauth/token/",
        "scopes": ["user.info.basic", "video.publish"],
        "setup": "TikTok for Developers: create an app, add Login Kit and Content Posting API (Direct Post) with the video.publish scope, and add the redirect URI "
                 "shown on this page. Until TikTok audits the app, posts are private to the account.",
    },
    "instagram": {
        "ready": True,
        "auth": "https://www.instagram.com/oauth/authorize",
        "token": "https://api.instagram.com/oauth/access_token",
        "scopes": ["instagram_business_basic", "instagram_business_content_publish"],
        "setup": "Meta for Developers: create an app with the Instagram API (Instagram Login), add the redirect URI shown on this page and the "
                 "Instagram professional account as a tester, then app review for instagram_business_content_publish. Instagram has no private posts: "
                 "only turn publishing on once you are ready to go public.",
    },
    "facebook": {"ready": False, "setup": "Facebook Page plus Meta app review for the Reels Publishing API."},
    "dryrun": {"ready": True, "setup": "Test account: walks the whole publishing path without touching any platform. No sign-in needed."},
}


def _write_secret(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        json.dump(data, f)
    os.replace(tmp, path)


def app_keys(platform):
    """Client id/secret for a platform: dashboard-saved file first, then the legacy .env variables (YouTube)."""
    p = SECRETS / "apps" / f"{platform}.json"
    if p.exists():
        return json.loads(p.read_text())
    if platform == "youtube" and os.environ.get("YOUTUBE_CLIENT_ID"):
        return {"client_id": os.environ["YOUTUBE_CLIENT_ID"], "client_secret": os.environ.get("YOUTUBE_CLIENT_SECRET", "")}
    return None


def save_app_keys(platform, client_id, client_secret):
    if platform not in PROVIDERS or platform == "dryrun":
        raise ValueError("unknown platform")
    _write_secret(SECRETS / "apps" / f"{platform}.json", {"client_id": client_id.strip(), "client_secret": client_secret.strip()})


def connected(ref):
    return ref != "none" and (SECRETS / f"{ref}.json").exists()


def overview(c):
    rows = c.execute(
        "SELECT pa.id, pa.channel_id, ch.name, pa.platform, pa.label, pa.external_id, pa.credential_ref, pa.enabled, pa.settings, pa.connected_at, "
        "(SELECT count(*) FROM publications pu WHERE pu.platform_account_id=pa.id) "
        "FROM platform_accounts pa JOIN channels ch ON ch.id=pa.channel_id WHERE pa.removed_at IS NULL ORDER BY pa.channel_id, pa.platform, pa.id").fetchall()
    accounts = [{
        "id": r[0], "channel_id": r[1], "channel": r[2], "platform": r[3], "label": r[4], "external_id": r[5],
        "enabled": r[7], "privacy": (r[8] or {}).get("privacy"), "title": (r[8] or {}).get("channel_title"),
        "connected": r[3] == "dryrun" or connected(r[6]), "connected_at": r[9], "publications": r[10],
        "ready": PROVIDERS[r[3]]["ready"],
    } for r in rows]
    channels = [{"id": i, "name": n} for i, n in c.execute("SELECT id, name FROM channels ORDER BY id").fetchall()]
    apps = {p: {"ready": v["ready"], "setup": v["setup"], "keys": p == "dryrun" or app_keys(p) is not None} for p, v in PROVIDERS.items()}
    return {"accounts": accounts, "channels": channels, "apps": apps, "redirect_uri": REDIRECT}


def add(c, channel_id, platform, label):
    if platform not in PLATFORMS:
        raise ValueError("unknown platform")
    if not c.execute("SELECT 1 FROM channels WHERE id=%s", (channel_id,)).fetchone():
        raise ValueError("unknown channel")
    aid = c.execute("INSERT INTO platform_accounts (channel_id, platform, label, credential_ref, enabled) VALUES (%s,%s,%s,'pending',false) RETURNING id",
                    (channel_id, platform, (label or "").strip()[:60] or None)).fetchone()[0]
    ref = "none" if platform == "dryrun" else f"{platform}-{channel_id}-{aid}"
    c.execute("UPDATE platform_accounts SET credential_ref=%s, external_id=COALESCE(external_id, %s) WHERE id=%s",
              (ref, f"dryrun-{channel_id}-{aid}" if platform == "dryrun" else None, aid))
    return aid


def start_connect(c, aid):
    row = c.execute("SELECT platform FROM platform_accounts WHERE id=%s AND removed_at IS NULL", (aid,)).fetchone()
    if not row:
        raise LookupError("no such account")
    prov = PROVIDERS[row[0]]
    if not prov["ready"] or "auth" not in prov:
        raise ValueError(f"{row[0]} sign-in isn't available yet: {prov['setup']}")
    keys = app_keys(row[0])
    if not keys:
        raise ValueError(f"Save the {row[0]} app keys first.")
    c.execute("DELETE FROM oauth_states WHERE created_at < now() - interval '10 minutes'")
    state = secrets.token_urlsafe(24)
    c.execute("INSERT INTO oauth_states (state, account_id) VALUES (%s,%s)", (state, aid))
    q = {"client_id": keys["client_id"], "redirect_uri": REDIRECT, "response_type": "code", "scope": " ".join(prov["scopes"]), "state": state}
    if row[0] == "youtube":
        q.update(access_type="offline", prompt="consent select_account")
    elif row[0] == "tiktok":
        q = {"client_key": keys["client_id"], **{k: v for k, v in q.items() if k != "client_id"}, "scope": ",".join(prov["scopes"])}
    else:
        q["scope"] = ",".join(prov["scopes"])
    return prov["auth"] + "?" + urllib.parse.urlencode(q)


def _form(http, url, data):
    return json.loads(http(urllib.request.Request(url, urllib.parse.urlencode(data).encode()), timeout=30).read())


def _get(http, url, token=None, **query):
    req = urllib.request.Request(url + "?" + urllib.parse.urlencode(query), headers={"Authorization": f"Bearer {token}"} if token else {})
    return json.loads(http(req, timeout=30).read())


def _tiktok(http, keys, code):
    tok = _form(http, PROVIDERS["tiktok"]["token"], {"code": code, "client_key": keys["client_id"], "client_secret": keys["client_secret"],
                                                     "redirect_uri": REDIRECT, "grant_type": "authorization_code"})
    if "refresh_token" not in tok:
        raise ValueError("TikTok returned no tokens: " + str(tok.get("error_description") or tok.get("error") or "check the app keys and redirect URI"))
    me = _get(http, "https://open.tiktokapis.com/v2/user/info/", tok["access_token"], fields="open_id,display_name").get("data", {}).get("user", {})
    secret = {"access_token": tok["access_token"], "refresh_token": tok["refresh_token"], "expires_at": time.time() + int(tok.get("expires_in", 86400)),
              "channel_title": me.get("display_name"), "channel_id": me.get("open_id") or tok.get("open_id")}
    return secret, secret["channel_id"], secret["channel_title"]


def _instagram(http, keys, code):
    short = _form(http, PROVIDERS["instagram"]["token"], {"client_id": keys["client_id"], "client_secret": keys["client_secret"], "code": code,
                                                          "redirect_uri": REDIRECT, "grant_type": "authorization_code"})
    short = (short.get("data") or [short])[0]
    if "access_token" not in short:
        raise ValueError("Instagram returned no token: " + str(short.get("error_message") or "check the app keys and redirect URI"))
    long = _get(http, "https://graph.instagram.com/access_token", grant_type="ig_exchange_token", client_secret=keys["client_secret"], access_token=short["access_token"])
    me = _get(http, "https://graph.instagram.com/v23.0/me", long["access_token"], fields="user_id,username")
    uid = str(me.get("user_id") or short.get("user_id"))
    secret = {"access_token": long["access_token"], "expires_at": time.time() + int(long.get("expires_in", 5184000)), "channel_title": me.get("username"), "channel_id": uid}
    return secret, uid, me.get("username")


def finish_connect(c, state, code, http=urllib.request.urlopen):
    row = c.execute("DELETE FROM oauth_states WHERE state=%s AND created_at > now() - interval '10 minutes' RETURNING account_id", (state,)).fetchone()
    if not row:
        raise ValueError("This sign-in link expired. Press Connect again.")
    aid = row[0]
    platform, ref = c.execute("SELECT platform, credential_ref FROM platform_accounts WHERE id=%s", (aid,)).fetchone()
    keys = app_keys(platform)
    if platform in ("tiktok", "instagram"):
        secret, ext, title = {"tiktok": _tiktok, "instagram": _instagram}[platform](http, keys, code)
        _write_secret(SECRETS / f"{ref}.json", secret)
        c.execute("UPDATE platform_accounts SET external_id=%s, connected_at=now(), settings = settings || %s::jsonb WHERE id=%s",
                  (ext, json.dumps({"channel_title": title}), aid))
        return {"id": aid, "title": title}
    body = urllib.parse.urlencode({"code": code, "client_id": keys["client_id"], "client_secret": keys["client_secret"],
                                   "redirect_uri": REDIRECT, "grant_type": "authorization_code"}).encode()
    tok = json.loads(http(urllib.request.Request(PROVIDERS[platform]["token"], body), timeout=30).read())
    if "refresh_token" not in tok:
        raise ValueError("Google returned no refresh token. Remove the app's access at myaccount.google.com/permissions and connect again.")
    me = json.loads(http(urllib.request.Request("https://www.googleapis.com/youtube/v3/channels?part=snippet&mine=true",
                                                headers={"Authorization": f"Bearer {tok['access_token']}"}), timeout=30).read())
    item = (me.get("items") or [{}])[0]
    title, ext = item.get("snippet", {}).get("title"), item.get("id")
    _write_secret(SECRETS / f"{ref}.json", {"refresh_token": tok["refresh_token"], "channel_title": title, "channel_id": ext})
    c.execute("UPDATE platform_accounts SET external_id=%s, connected_at=now(), settings = settings || %s::jsonb WHERE id=%s",
              (ext, json.dumps({"channel_title": title}), aid))
    return {"id": aid, "title": title}


def update(c, aid, enabled=None, privacy=None, label=None):
    row = c.execute("SELECT platform, credential_ref FROM platform_accounts WHERE id=%s AND removed_at IS NULL", (aid,)).fetchone()
    if not row:
        raise LookupError("no such account")
    if enabled:
        if not PROVIDERS[row[0]]["ready"]:
            raise ValueError(f"{row[0]} can't publish yet: {PROVIDERS[row[0]]['setup']}")
        if row[0] != "dryrun" and not connected(row[1]):
            raise ValueError("Connect the account before turning publishing on.")
    if enabled is not None:
        c.execute("UPDATE platform_accounts SET enabled=%s WHERE id=%s", (enabled, aid))
    if privacy in ("private", "unlisted", "public"):
        c.execute("UPDATE platform_accounts SET settings = settings || %s::jsonb WHERE id=%s", (json.dumps({"privacy": privacy}), aid))
    if label is not None:
        c.execute("UPDATE platform_accounts SET label=%s WHERE id=%s", (label.strip()[:60] or None, aid))


def remove(c, aid):
    """Gone from every list and disconnected. A row with published videos stays, hidden, so their history survives."""
    row = c.execute("SELECT credential_ref, (SELECT count(*) FROM publications WHERE platform_account_id=%s) FROM platform_accounts "
                    "WHERE id=%s AND removed_at IS NULL", (aid, aid)).fetchone()
    if not row:
        raise LookupError("no such account")
    if row[1]:
        c.execute("UPDATE platform_accounts SET removed_at=now(), enabled=false, connected_at=NULL WHERE id=%s", (aid,))
        c.execute("DELETE FROM oauth_states WHERE account_id=%s", (aid,))
        hit = [r[0] for r in c.execute("UPDATE publications SET status='removed', error='account removed' WHERE platform_account_id=%s "
                                       "AND status IN ('scheduled','uploading','processing') RETURNING production_id", (aid,)).fetchall()]
        # a video that was only waiting for this account must not sit in 'scheduled' for ever
        c.execute("UPDATE productions p SET status=CASE WHEN EXISTS (SELECT 1 FROM publications x WHERE x.production_id=p.id "
                  "AND x.status='published') THEN 'published' ELSE 'approved' END, updated_at=now() WHERE p.id=ANY(%s) "
                  "AND p.status='scheduled' AND NOT EXISTS (SELECT 1 FROM publications x WHERE x.production_id=p.id "
                  "AND x.status IN ('scheduled','uploading','processing'))", (hit,))
    else:
        c.execute("DELETE FROM platform_accounts WHERE id=%s", (aid,))
    if row[0] not in ("none", "pending"):
        (SECRETS / f"{row[0]}.json").unlink(missing_ok=True)
