#!/usr/bin/env python3
"""One-time YouTube authorization for one channel. Run on your Mac, sign in, pick the channel's brand account.

  YOUTUBE_CLIENT_ID=... YOUTUBE_CLIENT_SECRET=... python3 scripts/youtube_auth.py CH03

For an account added in the dashboard, pass the id it shows (for example CH05-12).
Writes secrets/youtube-CH03.json (chmod 600) containing only the refresh token. Copy it to emeruth:
  scp secrets/youtube-CH03.json emeruth:compose/fphouse/secrets/
Scopes: upload, read own channel, read own analytics (least privilege for publishing + analytics).
Uses only the standard library and talks only to Google's OAuth endpoints on your machine.
"""
import http.server, json, os, secrets, sys, urllib.parse, urllib.request, webbrowser
from pathlib import Path

SCOPES = ["https://www.googleapis.com/auth/youtube.upload", "https://www.googleapis.com/auth/youtube.readonly",
          "https://www.googleapis.com/auth/yt-analytics.readonly", "https://www.googleapis.com/auth/yt-analytics-monetary.readonly"]
PORT = 8765


def main(channel):
    cid, secret = os.environ["YOUTUBE_CLIENT_ID"], os.environ["YOUTUBE_CLIENT_SECRET"]
    state, redirect = secrets.token_urlsafe(16), f"http://127.0.0.1:{PORT}"
    url = "https://accounts.google.com/o/oauth2/v2/auth?" + urllib.parse.urlencode({
        "client_id": cid, "redirect_uri": redirect, "response_type": "code", "scope": " ".join(SCOPES),
        "access_type": "offline", "prompt": "consent select_account", "state": state})
    got = {}

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            q = dict(urllib.parse.parse_qsl(urllib.parse.urlparse(self.path).query))
            if q.get("state") == state and "code" in q:
                got["code"] = q["code"]
                msg = "Authorized. You can close this tab and go back to the terminal."
            else:
                msg = "Authorization failed or was cancelled: " + q.get("error", "state mismatch")
            self.send_response(200); self.send_header("Content-Type", "text/plain"); self.end_headers(); self.wfile.write(msg.encode())

        def log_message(self, *a):
            pass

    print(f"Opening Google sign-in for {channel}. Choose the YouTube brand account for this channel.")
    webbrowser.open(url)
    with http.server.HTTPServer(("127.0.0.1", PORT), Handler) as srv:
        while "code" not in got:
            srv.handle_request()
    body = urllib.parse.urlencode({"code": got["code"], "client_id": cid, "client_secret": secret,
                                   "redirect_uri": redirect, "grant_type": "authorization_code"}).encode()
    tok = json.loads(urllib.request.urlopen(urllib.request.Request("https://oauth2.googleapis.com/token", body)).read())
    if "refresh_token" not in tok:
        sys.exit("Google returned no refresh token. Remove the app's access at myaccount.google.com/permissions and run again.")
    me = json.loads(urllib.request.urlopen(urllib.request.Request(
        "https://www.googleapis.com/youtube/v3/channels?part=snippet&mine=true",
        headers={"Authorization": f"Bearer {tok['access_token']}"})).read())
    title = me["items"][0]["snippet"]["title"] if me.get("items") else "unknown"
    out = Path("secrets") / f"youtube-{channel}.json"
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps({"refresh_token": tok["refresh_token"], "channel_title": title, "channel_id": me["items"][0]["id"] if me.get("items") else None}))
    out.chmod(0o600)
    print(f"Saved {out} for YouTube channel '{title}'. Next: scp {out} emeruth:compose/fphouse/secrets/")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else sys.exit("usage: youtube_auth.py CH01|CH02|CH03|CH04"))
