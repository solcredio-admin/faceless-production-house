"""Phase 12: three title + thumbnail packages per episode, and the thumbnail test after publishing.

Each thumbnail is live for settings.content.long.package_days; the one with the best click-through rate stays, and its
archetype earns a win that learning.choose uses for the next episode. Only thumbnails are swapped: changing a title
needs the youtube.force-ssl permission, which the connected accounts did not grant.
"""
import csv, io, json, math, re, subprocess, tempfile, urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import learning
import llm
from production import db, latest, save_artifact
from render import ass_time, no_dashes, run

W, H = 1280, 720
SAFE = (64, 48, W - 64, H - 48)       # x0, y0, x1, y1
STAMP = (W - 230, H - 110, W, H)      # YouTube draws the duration here
SIZES = (190, 170, 150, 130, 110, 96)
GLYPH, LINE = 0.50, 1.15              # Anton: average capital width and line height, in font sizes
ARCHETYPES = {
    "question": "ask the one question the episode answers; thumbnail text is the question cut to its core",
    "contrast": "set what people believe against what is true; thumbnail text states the surprising side",
    "number": "lead with the most striking number from the script; thumbnail text holds that number",
    "consequence": "name what happened because of it, never why; thumbnail text is the outcome",
    "hidden_cause": "point at the overlooked thing behind a familiar event; thumbnail text names it without explaining",
}
SCHEMA = {"type": "object", "additionalProperties": False, "required": ["packages"], "properties": {"packages": {
    "type": "array", "minItems": 3, "maxItems": 3, "items": {
        "type": "object", "additionalProperties": False, "required": ["archetype", "title", "thumb_text"],
        "properties": {"archetype": {"type": "string"}, "title": {"type": "string"}, "thumb_text": {"type": "string"}}}}}}
NUM = re.compile(r"\d[\d,.]*")


# ---------- learning ----------

def archetype_stats(c, channel):
    """Wins and losses per archetype; other channels' tests count half, as for every other arm."""
    rows = c.execute("SELECT p.channel_id=%s, pt.archetype, count(*) FILTER (WHERE outcome='won'), count(*) FILTER (WHERE outcome='lost') "
                     "FROM package_tests pt JOIN publications pu ON pu.id=pt.publication_id JOIN productions p ON p.id=pu.production_id "
                     "WHERE outcome IN ('won','lost') GROUP BY 1, 2", (channel,)).fetchall()
    return learning.blend({a: (w, l) for own, a, w, l in rows if own}, {a: (w, l) for own, a, w, l in rows if not own})


def pick_three(stats, rng=None):
    """Three different archetypes, the likeliest winner first."""
    left, out = list(ARCHETYPES), []
    while len(out) < 3:
        out.append(learning.choose(left, stats, **({"rng": rng} if rng else {})))
        left.remove(out[-1])
    return out


# ---------- titles ----------

def reply_json(text):
    return json.loads(re.search(r"\{.*\}", text, re.S).group(0))


def check_packages(d, wanted, script_text):
    """The packages in the wanted order, or ValueError saying what to fix. Pure."""
    by, spoken, out, bad = {p["archetype"]: p for p in d["packages"]}, {n.strip(".,") for n in NUM.findall(script_text)}, [], []
    for a in wanted:
        p = by.get(a)
        if not p:
            raise ValueError(f"write one package for each of: {', '.join(wanted)}")
        clean = lambda s: no_dashes(re.sub(r'^[\s"\']+|[\s"\']+$', "", s))
        title, text = clean(p["title"]), clean(p["thumb_text"]).rstrip(".").upper()
        if not 10 <= len(title) <= 70:
            bad.append(f"{a}: title must be 10 to 70 characters")
        if not 1 <= len(text.split()) <= 4 or not thumb_layout(text):
            bad.append(f"{a}: thumb_text must be 1 to 4 short words")
        if text.lower() == title.lower():
            bad.append(f"{a}: thumb_text must not repeat the title")
        if stray := {n.strip(".,") for n in NUM.findall(title + " " + text)} - spoken:
            bad.append(f"{a}: these numbers are not in the script: {', '.join(sorted(stray))}")
        out.append({"archetype": a, "title": title, "thumb_text": text})
    if bad:
        raise ValueError("; ".join(bad))
    return out


def packages(c, pid, channel, script_text, hint=""):
    wanted, feedback = pick_three(archetype_stats(c, channel)), ""
    prompt = (f"Script:\n{script_text[:6000]}\n\nWrite 3 title and thumbnail packages for this episode, one per archetype:\n"
              + "\n".join(f"- {a}: {ARCHETYPES[a]}" for a in wanted)
              + "\nReply with JSON. title: under 60 characters, honest and specific. thumb_text: at most 4 words that add to the title instead of "
              f"repeating it. Use only numbers from the script. No em dashes, en dashes, emojis or hashtags.\n{hint}")
    for _ in range(3):
        text, _usage = llm.complete(c, "writer", [{"role": "system", "content": "You write honest YouTube titles and thumbnails that earn the click and keep the promise."},
                                                  {"role": "user", "content": prompt + feedback}],
                                    max_tokens=500, production_id=pid, task="packaging", temperature=0.7, schema=SCHEMA)
        c.commit()
        try:
            return check_packages(reply_json(text), wanted, script_text)
        except (AttributeError, KeyError, TypeError, ValueError) as e:
            feedback = f"\n\nYour previous reply was refused: {e}. Reply with the corrected JSON."
    raise RuntimeError(f"no usable title packages after 3 attempts ({feedback.strip()[:300]})")


# ---------- thumbnails ----------

def thumb_layout(text):
    """{"size", "lines", "box"}: one or two words a line, as large as fits in the left part, inside the safe zone and clear
    of the duration stamp. None when it cannot fit. Pure."""
    words = text.split()
    lines = [" ".join(words[i:i + 2]) for i in range(0, len(words), 2)] if len(words) > 2 else words
    for size in SIZES:
        w, h = max(map(len, lines), default=0) * size * GLYPH, len(lines) * size * LINE
        box = (SAFE[0], round((H - h) / 2), round(SAFE[0] + w), round((H + h) / 2))
        clear = box[2] <= STAMP[0] or box[3] <= STAMP[1]
        if words and box[2] <= W * 0.68 and box[1] >= SAFE[1] and box[3] <= SAFE[3] and clear:
            return {"size": size, "lines": lines, "box": box}
    return None


def quiet_moments(times, busy, n=12):
    """Middles of scenes with no words or numbers drawn over the picture, spread over the episode. Pure."""
    mids = [round((s + e) / 2, 2) for s, e in times]
    free = [m for m in mids if not any(a - 0.5 < m < b + 0.5 for a, b in busy)] or mids
    return free[::max(1, math.ceil(len(free) / n))]


def draw(mp4, at_s, text, accent, out):
    """A caption-free part of the frame, darkened on the left, with at most four large words."""
    spot = thumb_layout(text)
    if not spot:
        raise ValueError(f"thumbnail text does not fit in safe zone: {text!r}")
    accent = (accent or "#F59E0B").lstrip("#").upper()
    bgr = "&H00%s%s%s" % tuple(accent[i:i + 2] for i in (4, 2, 0))
    with tempfile.TemporaryDirectory() as tmp:
        ass = Path(tmp) / "t.ass"
        body = "\\N".join(re.sub(r"[{}\\]", "", l) if i else r"{\1c%s&}%s{\1c&HFFFFFF&}" % (bgr, re.sub(r"[{}\\]", "", l)) for i, l in enumerate(spot["lines"]))
        ass.write_text(f"[Script Info]\nScriptType: v4.00+\nPlayResX: {W}\nPlayResY: {H}\nWrapStyle: 2\n\n[V4+ Styles]\n"
                       "Format: Name, Fontname, Fontsize, PrimaryColour, OutlineColour, BackColour, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV\n"
                       f"Style: T,Anton,{spot['size']},&H00FFFFFF,&H00000000,&H80000000,1,8,5,4,{SAFE[0]},0,0\n\n"
                       "[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n"
                       f"Dialogue: 0,{ass_time(0)},{ass_time(99999)},T,,0,0,0,,{body}\n")
        shade = ",".join(f"drawbox=x={x}:y=0:w=16:h=ih:color=black@{0.62 - 0.62 * x / 960:.3f}:t=fill" for x in range(0, 960, 16))
        # rows 90 to 864 of a 1080 px frame lie between the top rule and the caption box
        run(["ffmpeg", "-y", "-loglevel", "error", "-ss", f"{at_s:.2f}", "-i", str(mp4), "-frames:v", "1", "-vf",
             f"crop=1376:774:272:90,scale={W}:{H},eq=saturation=1.25:contrast=1.08,{shade},ass=t.ass", "-q:v", "3", str(Path(out).resolve())],
            timeout=120, cwd=tmp)


def thumbnails(c, pid, pack, times, busy, accent):
    """One picture per package, the first package last so it is the newest version: the one publish() uploads."""
    import multimodal_qa
    mp4, _ = latest(c, pid, "render")
    sha = c.execute("SELECT sha256 FROM artifacts WHERE production_id=%s AND kind='render' ORDER BY version DESC LIMIT 1", (pid,)).fetchone()[0]
    def punch(at):
        s = multimodal_qa._probe_signalstats(mp4, at)
        return s.get("ymax", 0) - s.get("ymin", 0) + 2 * s.get("satavg", 0)
    best = sorted(quiet_moments(times, busy), key=punch, reverse=True)
    for i in reversed(range(len(pack))):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "thumb.jpg"
            at = best[i % len(best)]
            draw(mp4, at, pack[i]["thumb_text"], accent, out)
            save_artifact(c, pid, "thumbnail", "assets/thumbnail-v{v}.jpg", out.read_bytes(),
                          {"at_s": at, "render_sha256": sha, "archetype": pack[i]["archetype"], "thumb_text": pack[i]["thumb_text"]})


# ---------- the test on YouTube ----------

REPORTS = "https://youtubereporting.googleapis.com/v1/"
PACIFIC = ZoneInfo("America/Los_Angeles")   # a report day


def days_live(start, end):
    """Whole report days one thumbnail was live: the days it changed on are mixed, so they do not count. Pure."""
    a, b = start.astimezone(PACIFIC).date() + timedelta(days=1), end.astimezone(PACIFIC).date()
    return {(a + timedelta(days=i)).strftime("%Y%m%d") for i in range((b - a).days)}


def verdict(rows, min_impressions):
    """rows: [(variant, impressions, rate)] -> {variant: outcome}. A win needs enough impressions and a lead over the
    runner-up that chance explains less than one time in ten. Pure. shortcut: one after another, not side by side, so
    falling interest in a video favours earlier thumbnails; use Studio's Test & Compare for a fair split."""
    ranked = sorted(rows, key=lambda r: -(r[2] or 0))
    draw_ = {v: "inconclusive" for v, _, _ in rows}
    if len(ranked) < 2 or any((n or 0) < min_impressions for _, n, _ in ranked):
        return draw_
    (first, n1, p1), (_, n2, p2) = ranked[:2]
    pooled = (n1 * p1 + n2 * p2) / (n1 + n2)
    spread = math.sqrt(pooled * (1 - pooled) * (1 / n1 + 1 / n2)) if 0 < pooled < 1 else 0
    if not spread or (p1 - p2) / spread < 1.28:
        return draw_
    return {v: "won" if v == first else "lost" for v, _, _ in rows}


def reach(tok, days, video):
    """{day: (impressions, rate 0..1)} for one video, from YouTube's daily reach report (ready about two days later).
    The first call creates the report job: the Analytics API has no thumbnail click-through rate."""
    def call(url, body=None):
        req = urllib.request.Request(url, json.dumps(body).encode() if body else None, {"Authorization": f"Bearer {tok}", "Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=60) as r:
            return r.read()
    jobs = json.loads(call(REPORTS + "jobs")).get("jobs", [])
    job = next((j["id"] for j in jobs if j["reportTypeId"] == "channel_reach_basic_a1"), None)
    if not job:
        call(REPORTS + "jobs", {"reportTypeId": "channel_reach_basic_a1", "name": "fphouse thumbnail tests"})
        return {}
    if not days:
        return {}
    start = datetime.strptime(min(days), "%Y%m%d") - timedelta(days=1)
    newest, page = {}, ""
    while page is not None:
        d = json.loads(call(f"{REPORTS}jobs/{job}/reports?startTimeAtOrAfter={start:%Y-%m-%dT00:00:00Z}" + (f"&pageToken={page}" if page else "")))
        for r in d.get("reports", []):
            if r["startTime"] not in newest or r["createTime"] > newest[r["startTime"]]["createTime"]:
                newest[r["startTime"]] = r   # YouTube reissues corrected days
        page = d.get("nextPageToken")
    totals = {}
    for r in newest.values():
        for row in csv.DictReader(io.StringIO(call(r["downloadUrl"]).decode())):
            day = row["date"].replace("-", "")
            if row["video_id"] == video and day in days:
                imp = int(float(row["video_thumbnail_impressions"] or 0))
                ctr = float(row["video_thumbnail_impressions_ctr"] or 0)
                prev_imp, prev_clicks = totals.get(day, (0, 0.0))
                totals[day] = (prev_imp + imp, prev_clicks + imp * ctr)
    return {day: (imp, clicks / imp if imp else 0.0) for day, (imp, clicks) in totals.items()}


def package_test(payload):
    """One step a day per episode: show the next thumbnail, or read the results and keep the best one."""
    from publishing import YouTube
    pub = payload["publication_id"]
    with db() as c:
        cfg = c.execute("SELECT value->'long' FROM settings WHERE key='content'").fetchone()[0]
        pid, video, cred, published = c.execute(
            "SELECT pu.production_id, pu.external_video_id, pa.credential_ref, pu.published_at FROM publications pu "
            "JOIN platform_accounts pa ON pa.id=pu.platform_account_id WHERE pu.id=%s", (pub,)).fetchone()
        yt, now = YouTube(), datetime.now(timezone.utc)
        tok = yt.token({"credential_ref": cred})
        def rows():
            return c.execute("SELECT variant, live_from, live_to, image, outcome FROM package_tests WHERE publication_id=%s ORDER BY variant", (pub,)).fetchall()
        def show(image):
            with tempfile.TemporaryDirectory() as tmp:
                f = Path(tmp) / "t.jpg"
                f.write_bytes(image)
                if (said := yt.set_thumbnail(tok, video, f)) != "set":
                    raise RuntimeError(f"thumbnail not changed: {said}")
        if not rows():
            reach(tok, (), video)   # ask for the report first: it covers only days after this, and without it there is no test
            found = c.execute("SELECT DISTINCT ON (meta->>'archetype') version, meta->>'archetype', meta->>'thumb_text', path FROM artifacts "
                              "WHERE production_id=%s AND kind='thumbnail' AND meta->>'render_sha256'=(SELECT sha256 FROM artifacts WHERE production_id=%s "
                              "AND kind='render' ORDER BY version DESC LIMIT 1) AND meta ? 'archetype' ORDER BY meta->>'archetype', version DESC", (pid, pid)).fetchall()
            for i, (_, archetype, text, path) in enumerate(sorted(found, reverse=True)):  # the newest is the one that was uploaded
                c.execute("INSERT INTO package_tests (publication_id, variant, archetype, thumb_text, image, live_from) VALUES (%s,%s,%s,%s,%s,%s)",
                          (pub, i, archetype, text, Path(path).read_bytes(), published if i == 0 else None))
            return {"publication_id": pub, "started": len(found)}
        tests = rows()
        if all(r[4] is not None for r in tests):
            return {"publication_id": pub, "skipped": "already finished"}
        live = next((r for r in tests if r[1] and not r[2]), None)
        if live:
            if now - live[1] < timedelta(days=cfg["package_days"]):
                return {"publication_id": pub, "live": live[0]}
            following = next((r for r in tests if not r[1]), None)
            if following:
                show(following[3])
                c.execute("UPDATE package_tests SET live_from=%s WHERE publication_id=%s AND variant=%s", (now, pub, following[0]))
            c.execute("UPDATE package_tests SET live_to=%s WHERE publication_id=%s AND variant=%s", (now, pub, live[0]))
            return {"publication_id": pub, "live": following[0] if following else live[0]}
        last = max(r[2] for r in tests)
        if now - last < timedelta(days=3):   # reports arrive two days late
            return {"publication_id": pub, "waiting": "reach report"}
        days = {r[0]: days_live(r[1], r[2]) for r in tests}
        try:
            seen = reach(tok, set().union(*days.values()), video)
        except OSError:
            if now - last < timedelta(days=10):
                raise
            seen = {}   # no numbers after all this time: put the reviewed first choice back
        if not seen and now - last < timedelta(days=10):
            return {"publication_id": pub, "waiting": "reach report"}
        result = []
        for v, own in days.items():
            got = [seen[d] for d in own if d in seen]
            n = sum(x for x, _ in got)
            result.append((v, n, sum(x * r for x, r in got) / n if n else 0.0))
        outcome = verdict(result, cfg["package_min_impressions"])
        by_variant = {r[0]: r[3] for r in tests}
        keep = next((v for v, o in outcome.items() if o == "won"), tests[0][0])
        if keep != tests[-1][0]:
            show(by_variant[keep])
        for v, n, rate in result:
            c.execute("UPDATE package_tests SET impressions=%s, ctr=%s, outcome=%s WHERE publication_id=%s AND variant=%s", (n, rate, outcome[v], pub, v))
        return {"publication_id": pub, "kept": keep, "outcome": outcome}
