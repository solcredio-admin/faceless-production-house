"""Phase 5 stages: assets -> render -> video_qa -> metadata -> awaiting_review.

assets:   the last checks before drawing (script review, optional edit decisions). No footage: Blender draws every scene.
render:   done by the renderer service (worker/mac) through /remote. Here: scene timing, captions and loudness helpers it shares.
video_qa: ffprobe + ebur128 + blackdetect + freezedetect against settings.render.qa. Failures never reach review.
metadata: title options (local LLM), description with source attribution, hashtags; then Telegram preview.
"""
import json, logging, os, re, subprocess, textwrap
from pathlib import Path

import tempfile

import captions
import edit_decisions
import llm
from notifications import telegram
from production import db, latest, save_artifact, set_status, style_for


def run(cmd, timeout=900, cwd=None):
    p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, cwd=cwd)
    if p.returncode != 0:
        raise RuntimeError(f"{cmd[0]} failed: {p.stderr[-800:]}")
    return p


# ---------- assets ----------
def assets(payload):
    """Blender draws every scene, so nothing is fetched. This is the last stop before hours of drawing: the script is reviewed here."""
    pid = payload["production_id"]
    with db() as c:
        board = json.loads(latest(c, pid, "storyboard")[0].read_text())
        content = c.execute("SELECT value FROM settings WHERE key='content'").fetchone()[0]
        c.execute("UPDATE productions SET visuals='blender' WHERE id=%s", (pid,))
        # an episode keeps its chapters and a Short cut from one keeps its hook card, which the editor does not know about
        if content.get("edit_decisions") and not (board.get("chapters") or board.get("hook_card")):
            words = json.loads(latest(c, pid, "words")[0].read_text())
            if board.get("words_sha") != edit_decisions.words_sha(words):  # new recording or keyword storyboard
                board = {"production_id": pid, **edit_decisions.decide(
                    c, words, style_for(c, pid), {"branded_background": True}, float(latest(c, pid, "narration")[1]["duration_s"]),
                    role=content.get("edit_llm", "claude"), production_id=pid, commit=c.commit, note=board.get("revision_note", ""))}
                save_artifact(c, pid, "storyboard", "storyboard/storyboard-v{v}.json", board)
    import review_bot  # imports this module's neighbours, so not at the top
    refused = review_bot.before_drawing(pid)
    if refused:
        return refused
    with db() as c:
        set_status(c, pid, "animating", {"scenes": len(board["scenes"])})
    return {"production_id": pid, "scenes": len(board["scenes"])}


# ---------- render ----------

def scene_times(scenes, words, audio_s):
    """Each scene runs from its first word's start to the next scene's first word. Pure, unit-tested."""
    starts, k = [], 0
    for sc in scenes:
        starts.append(0.0 if not starts else words[min(k, len(words) - 1)]["s"])
        k += len(sc["narration"].split())
    ends = starts[1:] + [audio_s + 0.4]
    return [(round(s, 3), round(e, 3)) for s, e in zip(starts, ends)]


def chapter_spans(board, times):
    """[(title, start, end)] of an episode's chapters; [] for a Short. Pure. times: scene_times of the board."""
    out = []
    for n, ch in enumerate(board.get("chapters") or []):
        own = [t for sc, t in zip(board["scenes"], times) if sc.get("chapter") == n]
        if own:
            out.append((ch["title"], own[0][0], own[-1][1]))
    return out


LONG = "long-16x9"   # episodes and curated video uploads


def frame(cfg, fmt):
    """Render settings for a production's format. Shorts use settings.render as it is."""
    if fmt != LONG:
        return cfg
    qa = {"qa": {**cfg["qa"], "max_mb": 800}} if "qa" in cfg else {}   # 10 minutes at the bit rate cap
    return {**cfg, "width": 1920, "height": 1080, "subtitle_margin_v": 90, **qa}


def narration_filter(wav, target_lufs):
    """Exact gain, then a peak limit. Single-pass loudnorm landed 2 to 3 LU under the target."""
    def loudness(chain):
        log_text = run(["ffmpeg", "-nostats", "-i", str(wav), "-af", f"{chain}ebur128", "-f", "null", "-"]).stderr
        return float(re.findall(r"I:\s+(-?[\d.]+) LUFS", log_text)[-1])

    def chain(gain):  # limit at 192 kHz so peaks between samples are caught; 0.75 leaves AAC room under -1 dBTP
        return f"volume={gain:.2f}dB,aresample=192000,alimiter=limit=0.75:level=disabled,aresample=48000"

    gain = target_lufs - loudness("")
    return chain(gain + target_lufs - loudness(chain(gain) + ","))  # the limiter eats some gain: add it back once


def caption_groups(timed, skip_hook=True):
    """timed: [(word, start, end)]. One line per group, none during the opening sentence (the hook is shown instead)."""
    grouped, cur = [], []
    for t in timed:  # same grouping as the SRT, but keep per-word times for karaoke
        if cur and (len(" ".join(x[0] for x in cur + [t])) > 24 or t[2] - cur[0][1] > 3.0):  # one line at 60 px
            grouped.append(cur); cur = []
        cur.append(t)
        if re.search(r"[.!?][\"'\u201d]?$", t[0]):
            grouped.append(cur); cur = []
    if cur:
        grouped.append(cur)
    hook_end = next((e for w, _, e in timed if re.search(r"[.!?][\"'\u201d]?$", w)), 0.0) if skip_hook else 0.0
    return [g for g in grouped if g[0][1] >= hook_end - 0.05]  # owner feedback: the hook is the caption at the start


def ass_time(t):
    h, r = divmod(t, 3600); m, s = divmod(r, 60)
    return f"{int(h)}:{int(m):02d}:{s:05.2f}"


SUB_SIZE = 60


def ass_subtitles(cues_words, brand, cfg, emphasis=()):
    """Karaoke: each word fills with the accent colour as it is spoken. One rounded translucent box per line
    (a drawing on a lower layer), so the background is clean instead of per-word patches."""
    acc = "&H00%s%s%s" % tuple(brand["accent"].lstrip("#").upper()[i:i + 2] for i in (4, 2, 0))  # ASS is BGR
    W, H, mv = cfg["width"], cfg["height"], cfg["subtitle_margin_v"]
    head = (f"[Script Info]\nScriptType: v4.00+\nPlayResX: {W}\nPlayResY: {H}\nWrapStyle: 2\n\n"
            "[V4+ Styles]\nFormat: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, "
            "Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding\n"
            f"Style: Sub,DejaVu Sans,{SUB_SIZE},{acc},&H00FFFFFF,&H00000000,&H00000000,-1,0,0,0,100,100,0,0,1,3,0,2,60,60,{mv},1\n"
            "Style: Box,DejaVu Sans,10,&H60000000,&H60000000,&H00000000,&H00000000,0,0,0,0,100,100,0,0,1,0,0,7,0,0,0,1\n\n"
            "[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n")
    lines = []
    for i, cue in enumerate(cues_words):
        start, end = cue[0][1], max(cue[-1][2], cue[0][1] + 0.8)
        # Never overlap the next line: libass stacks overlapping ones, pushing the text up and its box down for good.
        if i + 1 < len(cues_words):
            end = min(end, cues_words[i + 1][0][1])
        text = " ".join(w for w, _, _ in cue)
        bw, bh = int(len(text) * SUB_SIZE * 0.53) + 48, int(SUB_SIZE * 1.5)  # DejaVu Sans Bold averages ~0.53 em per char
        x0, y0, r = (W - bw) // 2, H - mv - bh + 12, 22
        box = (f"{{\\p1}}m {x0 + r} {y0} l {x0 + bw - r} {y0} b {x0 + bw} {y0} {x0 + bw} {y0} {x0 + bw} {y0 + r} "
               f"l {x0 + bw} {y0 + bh - r} b {x0 + bw} {y0 + bh} {x0 + bw} {y0 + bh} {x0 + bw - r} {y0 + bh} "
               f"l {x0 + r} {y0 + bh} b {x0} {y0 + bh} {x0} {y0 + bh} {x0} {y0 + bh - r} l {x0} {y0 + r} b {x0} {y0} {x0} {y0} {x0 + r} {y0}{{\\p0}}")
        lines.append(f"Dialogue: 0,{ass_time(start)},{ass_time(end)},Box,,0,0,0,,{{\\pos(0,0)}}{box}")
        # \kf runs from the line start, so each word lasts until the next word begins (pauses included).
        nxt = [x[1] for x in cue[1:]] + [cue[-1][2]]
        big = lambda s: r"\fscx118\fscy118" if s in emphasis else r"\fscx100\fscy100" if emphasis else ""
        clean = lambda w: re.sub(r'[{}]', '', re.sub('[\u2014\u2013]', ', ', w))
        parts = [f"{{\\kf{max(1, int(round((n - s) * 100)))}{big(s)}}}{clean(w)}" for (w, s, _), n in zip(cue, nxt)]
        lines.append(f"Dialogue: 1,{ass_time(start)},{ass_time(end)},Sub,,0,0,0,,{{\\pos({W // 2},{H - mv})}}{' '.join(parts)}")
    return head + "\n".join(lines) + "\n"


def funnel(board, brand, cfg, total):
    """ASS events appended to the captions of a Short cut from an episode: a progress bar, and an end card naming the episode. Pure."""
    if not board.get("funnel"):
        return ""
    acc = "&H%s%s%s&" % tuple(brand["accent"].lstrip("#").upper()[i:i + 2] for i in (4, 2, 0))
    W, H, ms = cfg["width"], cfg["height"], round(total * 1000)
    end, card = ass_time(total), ass_time(max(total - 3.0, 0))
    title = re.sub(r"[{}\\]", "", no_dashes(board["funnel"].get("title") or ""))
    lines, y = textwrap.wrap(title, 26)[:3], int(H * 0.55)   # above the captions, clear of the app's side buttons
    h = 130 + 76 * len(lines)
    return "\n".join([
        f"Dialogue: 2,{ass_time(0)},{end},Box,,0,0,0,,{{\\pos(0,0)\\c{acc}\\1a&H00&\\fscx0\\t(0,{ms},\\fscx100)\\p1}}m 0 0 l {W} 0 l {W} 12 l 0 12{{\\p0}}",
        f"Dialogue: 2,{card},{end},Box,,0,0,0,,{{\\pos(0,0)\\1a&H18&\\fad(200,0)\\p1}}m 90 {y} l {W - 90} {y} l {W - 90} {y + h} l 90 {y + h}{{\\p0}}",
        f"Dialogue: 3,{card},{end},Sub,,0,0,0,,{{\\an8\\pos({W // 2},{y + 24})\\fs50\\fad(200,0)}}FULL EPISODE ON THIS CHANNEL",
        f"Dialogue: 3,{card},{end},Sub,,0,0,0,,{{\\an8\\pos({W // 2},{y + 100})\\1c&HFFFFFF&\\fad(200,0)}}" + "\\N".join(lines)]) + "\n"


# ---------- media QA ----------

def parse_qa(probe, ebur, black, freeze):
    """Turn raw ffprobe/ffmpeg output into measurements. Pure, unit-tested."""
    v = next((s for s in probe["streams"] if s["codec_type"] == "video"), {})
    a = next((s for s in probe["streams"] if s["codec_type"] == "audio"), None)
    num, den = (v.get("r_frame_rate", "0/1").split("/") + ["1"])[:2]
    lufs = re.findall(r"I:\s+(-?[\d.]+) LUFS", ebur)
    peak = re.findall(r"Peak:\s+(-?[\d.]+) dBFS", ebur)
    blacks = [float(x) for x in re.findall(r"black_duration:([\d.]+)", black)]
    freezes = [float(x) for x in re.findall(r"freeze_duration: ?([\d.]+)", freeze)]
    sar = v.get("sample_aspect_ratio", "1:1")
    sar = "1:1" if sar in ("N/A", "0:1", None) else sar
    return {"width": v.get("width"), "height": v.get("height"), "sar": sar, "fps": round(int(num) / max(int(den), 1), 2),
            "duration_s": round(float(probe["format"]["duration"]), 2), "has_audio": a is not None,
            "mb": round(int(probe["format"]["size"]) / 1e6, 1),
            "lufs": float(lufs[-1]) if lufs else None, "true_peak_db": float(peak[-1]) if peak else None,
            "max_black_s": max(blacks, default=0.0), "max_freeze_s": max(freezes, default=0.0)}


def judge(m, cfg, narration_s, has_subtitles):
    q = cfg["qa"]
    checks = {
        "resolution": (m["width"], m["height"]) == (cfg["width"], cfg["height"]),
        "aspect_16_9" if cfg["width"] > cfg["height"] else "aspect_9_16":
            bool(m["width"]) and abs(m["width"] / m["height"] - cfg["width"] / cfg["height"]) < 0.01 and m.get("sar", "1:1") == "1:1",
        "fps": abs(m["fps"] - cfg["fps"]) < 0.1,
        "duration": abs(m["duration_s"] - narration_s) <= q["duration_tolerance_s"] + 0.5,
        "audio_present": m["has_audio"],
        "loudness": m["lufs"] is not None and q["lufs_min"] <= m["lufs"] <= q["lufs_max"],
        "true_peak": m["true_peak_db"] is not None and m["true_peak_db"] <= q["true_peak_max"],
        "no_black_frames": m["max_black_s"] <= q["max_black_s"],
        "no_frozen_frames": m["max_freeze_s"] <= q["max_freeze_s"],
        "size": m["mb"] <= q["max_mb"],
        "subtitles": has_subtitles,
    }
    return all(checks.values()), checks


def video_qa(payload):
    pid = payload["production_id"]
    with db() as c:
        cfg = frame(c.execute("SELECT value FROM settings WHERE key='render'").fetchone()[0],
                    c.execute("SELECT format FROM productions WHERE id=%s", (pid,)).fetchone()[0])
        mp4, _ = latest(c, pid, "render")
        _, nmeta = latest(c, pid, "narration")
        has_subs = c.execute("SELECT count(*) FROM artifacts WHERE production_id=%s AND kind='srt'", (pid,)).fetchone()[0] > 0
        probe = json.loads(run(["ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", str(mp4)]).stdout)
        ebur = run(["ffmpeg", "-nostats", "-i", str(mp4), "-af", "ebur128=peak=true", "-f", "null", "-"]).stderr
        vid = run(["ffmpeg", "-nostats", "-i", str(mp4), "-vf", "blackdetect=d=0.3:pix_th=0.02,freezedetect=n=-60dB:d=2", "-an", "-f", "null", "-"]).stderr
        m = parse_qa(probe, ebur, vid, vid)
        ok, checks = judge(m, cfg, float(nmeta["duration_s"]), has_subs)
        render_row = c.execute("SELECT id FROM artifacts WHERE production_id=%s AND kind='render' ORDER BY version DESC LIMIT 1", (pid,)).fetchone()[0]
        score = round(100 * sum(checks.values()) / len(checks), 1)
        c.execute("INSERT INTO qa_reports (production_id, render_artifact, passed, score, checks) VALUES (%s,%s,%s,%s,%s)",
                  (pid, render_row, ok, score, json.dumps({"measurements": m, "checks": checks})))
        if not ok:
            c.commit()
            raise RuntimeError(f"media QA failed: {[k for k, v in checks.items() if not v]} {m}")
        try:
            at = hook_time(json.loads(latest(c, pid, "words")[0].read_text()))
        except RuntimeError:
            at = 1.5
        thumbnail(c, pid, at, 720)
        set_status(c, pid, "metadata", {"qa_score": score})
        return {"production_id": pid, "passed": True, **m}


# ---------- metadata ----------

def hook_time(words):
    """When the whole opening sentence is on screen: just after its last word. Pure."""
    return next((w["e"] for w in words if re.search(r"[.!?]$", w["w"])), 1.0) + 0.1


def thumbnail(c, pid, at_s, width):
    """A frame of the finished video with the hook on it. Optional: a failure never holds a video back."""
    try:
        mp4, _ = latest(c, pid, "render")
        sha = c.execute("SELECT sha256 FROM artifacts WHERE production_id=%s AND kind='render' ORDER BY version DESC LIMIT 1", (pid,)).fetchone()[0]
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "thumb.png"
            run(["ffmpeg", "-y", "-loglevel", "error", "-ss", f"{at_s:.2f}", "-i", str(mp4), "-frames:v", "1",
                 "-vf", f"scale={width}:-2", str(out)], timeout=60)
            save_artifact(c, pid, "thumbnail", "assets/thumbnail-v{v}.png", out.read_bytes(), {"at_s": round(at_s, 2), "render_sha256": sha})
    except Exception as e:
        logging.getLogger("fphouse").warning("%s: no thumbnail: %s", pid, e)



def frame_candidates(c, pid, n=6):
    """n small frames spread over the finished video, as data URIs, for the thumbnail picker. Our own render, so plain ffmpeg."""
    import base64
    mp4, _ = latest(c, pid, "render")
    length = float(run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(mp4)], timeout=60).stdout.strip())
    out = []
    for i in range(n):
        at = round(length * (i + 0.5) / n, 2)
        jpg = subprocess.run(["ffmpeg", "-loglevel", "error", "-ss", f"{at:.2f}", "-i", str(mp4), "-frames:v", "1", "-vf", "scale=360:-2",
                              "-q:v", "6", "-f", "image2pipe", "-vcodec", "mjpeg", "-"], capture_output=True, timeout=60).stdout
        if jpg:
            out.append({"at_s": at, "data": "data:image/jpeg;base64," + base64.b64encode(jpg).decode()})
    return out


def save_custom_thumbnail(c, pid, data):
    """A reviewer's own picture (PNG or JPEG, up to 2 MB, the YouTube limit) as the thumbnail of the current render. Returns the artifact version."""
    if len(data) > 2 * 1024 * 1024:
        raise ValueError("the picture is over 2 MB")
    ext = "png" if data[:8] == b"\x89PNG\r\n\x1a\n" else "jpg" if data[:3] == b"\xff\xd8\xff" else None
    if not ext:
        raise ValueError("use a PNG or JPEG picture")
    sha = c.execute("SELECT sha256 FROM artifacts WHERE production_id=%s AND kind='render' ORDER BY version DESC LIMIT 1", (pid,)).fetchone()[0]
    return save_artifact(c, pid, "thumbnail", "assets/thumbnail-v{v}." + ext, data, {"custom": True, "render_sha256": sha})[1]


def no_dashes(text):
    """Owner rule: no em/en dashes in titles. A joined en dash (1914\u20131918) becomes a hyphen, any other a comma."""
    text = re.sub(r"(?<=\w)\u2013(?=\w)", "-", text)
    return re.sub(r"\s*[\u2014\u2013]\s*", ", ", text).strip(" ,")


def credits(c, pid, sheet):
    """Sources, voice and footage lines every description carries."""
    creators = [r[0] for r in c.execute(
        "SELECT DISTINCT a.attribution FROM assets a JOIN production_assets pa ON pa.asset_id=a.id "
        "JOIN productions p ON p.id=pa.production_id WHERE pa.production_id=%s AND p.visuals IS DISTINCT FROM 'blender'", (pid,))]
    visuals = ("Footage from Pixabay: " + "; ".join(x.replace(" on Pixabay", "") for x in creators) + ". Graphics: original.") if creators else "Visuals: original graphics."
    second = f"Also: {sheet['second_url']}\n" if sheet.get("second_url") else ""
    return f"Source: {sheet['source_url']} (Wikipedia, CC BY-SA)\n{second}Narration: AI voice (Kokoro). {visuals}"


def metadata(payload):
    pid = payload["production_id"]
    with db() as c:
        script_text = latest(c, pid, "script")[0].read_text()
        sheet = json.loads(latest(c, pid, "factsheet")[0].read_text())
        ch, ch_name, niche, strategy, formula_id, fmt, clip = c.execute("SELECT p.channel_id, ch.name, ch.niche, ch.strategy, p.formula_id, p.format, CASE WHEN p.parent_id IS NOT NULL THEN p.clip END FROM productions p JOIN channels ch ON ch.id=p.channel_id WHERE p.id=%s", (pid,)).fetchone()
        rules = captions.rules(strategy)
        import formulas as _formulas
        formula_hint = _formulas.title_prompt_hint(_formulas.get_formula(c, formula_id)) if formula_id else ""
        formula_line = f"\n{formula_hint}" if formula_hint else ""
        if fmt == LONG:
            import longform
            return longform.metadata(c, pid, script_text, sheet, ch, ch_name, niche, rules, formula_hint)
        text, _ = llm.complete(c, "writer", [
            {"role": "system", "content": "You write honest, specific YouTube Shorts titles. No clickbait that the video does not deliver."},
            {"role": "user", "content": f"Script:\n{script_text}\n\nWrite 3 alternative titles, each under 60 characters, one per line, no numbering, no quotes, no emojis, no hashtags.{formula_line}" + captions.style_hint(rules)}],
            max_tokens=120, production_id=pid, task="titles", temperature=0.7)
        titles = [no_dashes(re.sub(r'^[\s\-\d.)"\']+|["\']+$', "", t).strip()) for t in text.splitlines()]
        titles = [t for t in titles if 10 <= len(t) <= 70][:3] or [no_dashes(sheet["topic"])[:60]]
        first = " ".join(re.split(r"(?<=[.!?])\s+", script_text)[:2])
        tags = ["#" + re.sub(r"[^A-Za-z0-9]", "", w) for w in [niche.split("-")[0], sheet["article"].split("(")[0], "shorts", "learn"] if w]
        kw_lines, tags = captions.apply(script_text, [], tags, rules)  # the niche's keyword and hashtag rules
        full = f"Full episode: {clip['parent_url']}\n\n" if clip else ""
        desc = f"{first}\n\n{full}{credits(c, pid, sheet)}\n\n{''.join(l + chr(10) + chr(10) for l in kw_lines)}{' '.join(dict.fromkeys(tags))}".strip()
        meta = {"title": titles[0], "title_options": titles, "description": desc, "hashtags": list(dict.fromkeys(tags)),
                "category": "Education", "made_for_kids": False, "synthetic_media_disclosure": False, "channel": ch_name}
        if clip:  # no API pins a comment or sets a Short's related video, so the review page shows the owner what to add
            meta["pinned_comment"] = f"Watch the full episode: {clip['parent_title']} {clip['parent_url']}"
        save_artifact(c, pid, "metadata", "metadata/youtube-v{v}.json", meta)
        set_status(c, pid, "staging", {"title": titles[0]})  # archiver copies to TrueNAS; playback_check confirms it plays
        return {"production_id": pid, "title": titles[0]}


MEDIA = os.environ.get("MEDIA_URL", "http://media:8080")


def playback_check(payload):
    """Stream the video from the TrueNAS media server exactly as the review page will, and verify it byte for byte.
    Waits up to 5 minutes for the archiver's copy; only then is the video put in the review queue."""
    import hashlib, time, urllib.error, urllib.request
    pid = payload["production_id"]
    with db() as c:
        path, sha, root = c.execute("SELECT a.path, a.sha256, p.storage_path FROM artifacts a JOIN productions p ON p.id=a.production_id "
                                    "WHERE a.production_id=%s AND a.kind='render' ORDER BY a.version DESC LIMIT 1", (pid,)).fetchone()
        url = f"{MEDIA}/media/{pid}/{path[len(root) + 1:]}"
        last = None
        for _ in range(30):
            try:
                with urllib.request.urlopen(url, timeout=60) as r:
                    h = hashlib.sha256()
                    for chunk in iter(lambda: r.read(1 << 20), b""):
                        h.update(chunk)
                if h.hexdigest() != sha:
                    raise RuntimeError("NAS copy differs from the render")
                rng = urllib.request.urlopen(urllib.request.Request(url, headers={"Range": "bytes=0-1023"}), timeout=30)
                if rng.status != 206:
                    raise RuntimeError(f"seeking not supported (status {rng.status})")
                break
            except urllib.error.HTTPError as e:
                last = f"HTTP {e.code}"
            except Exception as e:  # not copied yet / NAS busy: wait and retry
                last = str(e)
            time.sleep(10)
        else:
            raise RuntimeError(f"video not playable from TrueNAS after 5 minutes: {last}")
        meta = json.loads(latest(c, pid, "metadata")[0].read_text())
        set_status(c, pid, "awaiting_review", {"playback": "verified from TrueNAS"})
        c.commit()
        notify_review(c, pid, meta)
        if c.execute("SELECT source FROM productions WHERE id=%s", (pid,)).fetchone()[0] == "script":
            telegram(f"Script of {pid} (human-supplied):\n\n{latest(c, pid, 'script')[0].read_text()[:3500]}")
        return {"production_id": pid, "playable": True, "url": url}


def notify_review(c, pid, meta):
    """Telegram: send the video itself so it can be watched on the phone."""
    import os, uuid, urllib.request
    tok, chat = os.environ.get("TELEGRAM_BOT_TOKEN"), os.environ.get("TELEGRAM_CHAT_ID")
    if not (tok and chat):
        return
    mp4, _ = latest(c, pid, "render")
    source, fmt = c.execute("SELECT source, format FROM productions WHERE id=%s", (pid,)).fetchone()
    cfg = frame(c.execute("SELECT value FROM settings WHERE key='render'").fetchone()[0], fmt)
    if mp4.stat().st_size > 49_000_000:
        url = os.environ.get("DASHBOARD_URL", "https://fphouse.ts.solcredio.net")
        telegram(f"Ready for review{'' if source == 'auto' else ' (curated)'}: {pid}\n{meta['channel']}\n\n{meta['title']}\n\nReview: {url}/review/{pid}")
        return
    dur = (c.execute("SELECT checks->'measurements'->>'duration_s' FROM qa_reports WHERE production_id=%s ORDER BY id DESC LIMIT 1",
                     (pid,)).fetchone() or [0])[0] or 0
    thumb = mp4.with_suffix(".thumb.jpg")
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-ss", "1.5", "-i", str(mp4), "-frames:v", "1", "-vf", "scale=320:-2", str(thumb)], timeout=60)
    url = os.environ.get("DASHBOARD_URL", "https://fphouse.ts.solcredio.net")
    caption = f"Ready for review{'' if source == 'auto' else ' (curated)'}: {pid}\n{meta['channel']}\n\n{meta['title']}\n\nReview: {url}/review/{pid}"[:1000]
    b = uuid.uuid4().hex
    body = b"".join([
        f"--{b}\r\nContent-Disposition: form-data; name=\"chat_id\"\r\n\r\n{chat}\r\n".encode(),
        f"--{b}\r\nContent-Disposition: form-data; name=\"caption\"\r\n\r\n{caption}\r\n".encode(),
        f"--{b}\r\nContent-Disposition: form-data; name=\"supports_streaming\"\r\n\r\ntrue\r\n".encode(),
        f"--{b}\r\nContent-Disposition: form-data; name=\"width\"\r\n\r\n{cfg['width']}\r\n".encode(),
        f"--{b}\r\nContent-Disposition: form-data; name=\"height\"\r\n\r\n{cfg['height']}\r\n".encode(),
        f"--{b}\r\nContent-Disposition: form-data; name=\"duration\"\r\n\r\n{int(round(float(dur)))}\r\n".encode(),
        *([f"--{b}\r\nContent-Disposition: form-data; name=\"thumbnail\"; filename=\"thumb.jpg\"\r\nContent-Type: image/jpeg\r\n\r\n".encode(),
           thumb.read_bytes(), b"\r\n"] if thumb.exists() else []),
        f"--{b}\r\nContent-Disposition: form-data; name=\"video\"; filename=\"{pid}.mp4\"\r\nContent-Type: video/mp4\r\n\r\n".encode(),
        mp4.read_bytes(), f"\r\n--{b}--\r\n".encode()])
    try:
        urllib.request.urlopen(urllib.request.Request(f"https://api.telegram.org/bot{tok}/sendVideo", body,
                                                      {"Content-Type": f"multipart/form-data; boundary={b}"}), timeout=120)
    except Exception as e:  # never fail the production over a notification; never log the URL (token)
        import logging
        logging.getLogger("fphouse").warning("telegram video failed: %s", type(e).__name__)
    finally:
        thumb.unlink(missing_ok=True)
