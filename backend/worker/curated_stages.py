"""The curated pipeline.

Talking-head video: ingest -> transcribe -> detect -> storyboard (Claude, on the Mac) -> assets -> rendering ->
video_qa -> metadata -> staging -> awaiting_review. The speaker's words are the script: Claude only points at word
indexes, so it can cut and emphasise but cannot rewrite or add anything.
Script (.txt): the existing storyboard -> tts -> ... pipeline; only video_qa and metadata come from here.
"""
import difflib, json, os, re, shutil, subprocess

import captions as captions_mod
import sandbox
import style_registry
from animate import bgr, clean, number_value, wrap_lines
from curated import config, event, root, sha256_file
from edit_decisions import ROOT as REPO, api_schema, sentence_ends
from production import WORK, db, latest, save_artifact, set_status, style_for
from render import LONG, ass_subtitles, ass_time, caption_groups, footage_filter, frame, hook_time, no_dashes, parse_qa, run, stock_clip, thumbnail

MARKER = "<!-- talking-head -->"
LOW_LOGPROB, LOW_WORD = -1.0, 0.4
MAX_GAP_S, PAD_S = 0.8, 0.15


def source_of(pid):
    with db() as c:
        row = c.execute("SELECT source FROM productions WHERE id=%s", (pid,)).fetchone()
    return row[0] if row else None


def format_of(c, pid):
    return c.execute("SELECT format FROM productions WHERE id=%s", (pid,)).fetchone()[0]


def max_broll(fmt):
    return 12 if fmt == LONG else 4


def info(c, pid):
    """What every curated event records: file name, niche, sha256."""
    name, slug, sha = c.execute("SELECT u.name, n.slug, u.sha256 FROM uploads u JOIN niches n ON n.id=u.channel_id "
                                "WHERE u.production_id=%s", (pid,)).fetchone()
    return {"file": name, "niche": slug, "sha256": sha}


def advance(c, pid, status, **extra):
    set_status(c, pid, status, {**info(c, pid), "actor": "pipeline", **extra})


def keep_file(c, pid, kind, path, meta):
    """Record a large working file where it is (outside the project folder, so the archiver does not copy it)."""
    v = c.execute("SELECT coalesce(max(version),0)+1 FROM artifacts WHERE production_id=%s AND kind=%s", (pid, kind)).fetchone()[0]
    c.execute("INSERT INTO artifacts (production_id, kind, version, path, sha256, meta) VALUES (%s,%s,%s,%s,%s,%s)",
              (pid, kind, v, str(path), sha256_file(path), json.dumps(meta)))


# ---------- ingest ----------

def ingest(payload):
    pid = payload["production_id"]
    with db() as c:
        name, rel, sha = c.execute("SELECT name, path, sha256 FROM uploads WHERE production_id=%s", (pid,)).fetchone()
        folder = sandbox.DIR / pid  # local scratch, safe to clear
        shutil.rmtree(folder, ignore_errors=True)
        folder.mkdir(parents=True)
        try:
            shutil.copyfile(root() / rel, folder / "input")
            if sha256_file(folder / "input") != sha:
                raise RuntimeError(f"{name}: the file on the NAS changed since it was registered")
            try:
                found = sandbox.call(folder, config(c)["max_seconds"], landscape=format_of(c, pid) == LONG)
            except sandbox.Rejected as e:
                raise RuntimeError(f"{name}: {e}")
            keep = WORK / "curated" / pid  # removed by ops.clear_curated_work once published or rejected
            keep.mkdir(parents=True, exist_ok=True)
            for f in ("clean.mp4", "audio.wav"):
                if (folder / f).is_symlink():
                    raise RuntimeError(f"{name}: sandbox returned a link")
                shutil.move(folder / f, keep / f)
        finally:
            shutil.rmtree(folder, ignore_errors=True)
        keep_file(c, pid, "source", keep / "clean.mp4", found)
        keep_file(c, pid, "audio", keep / "audio.wav", found)
        advance(c, pid, "transcribe", duration_s=found["duration_s"])
        return {"production_id": pid, **found, "silences": len(found["silences"])}


# ---------- transcribe ----------

def whisper(wav):
    from faster_whisper import WhisperModel
    model = WhisperModel("base", device="cpu", compute_type="int8", cpu_threads=5, download_root="/models/hf")
    segments, meta = model.transcribe(str(wav), word_timestamps=True, vad_filter=False)
    segments = list(segments)
    words = [{"w": w.word.strip(), "s": float(w.start), "e": float(w.end), "p": float(w.probability)}
             for s in segments for w in s.words if w.word.strip()]
    low = [{"s": round(float(s.start), 1), "e": round(float(s.end), 1), "text": s.text.strip()[:120]} for s in segments
           if s.avg_logprob < LOW_LOGPROB or any(w.probability < LOW_WORD for w in s.words)]
    return {"language": meta.language, "words": words, "low_confidence": low}


def transcribe(payload):
    pid = payload["production_id"]
    with db() as c:
        t = whisper(latest(c, pid, "audio")[0])
        if len(t["words"]) < 3:
            raise RuntimeError(f"{info(c, pid)['file']}: no speech found in the audio")
        want = c.execute("SELECT ch.language FROM productions p JOIN channels ch ON ch.id=p.channel_id WHERE p.id=%s", (pid,)).fetchone()[0]
        warnings = [] if t["language"] == want else [f"Detected language '{t['language']}', the niche is set to '{want}'"]
        warnings += [f"Low-confidence transcript at {x['s']} to {x['e']} s: {x['text']}" for x in t["low_confidence"][:8]]
        save_artifact(c, pid, "transcript", "subtitles/transcript-v{v}.json", t, {"warnings": warnings})
        advance(c, pid, "detect", language=t["language"], warnings=warnings)
        return {"production_id": pid, "words": len(t["words"]), "language": t["language"], "low_confidence": len(t["low_confidence"])}


# ---------- detect ----------

def sentence_spans(words):
    spans, start = [], 0
    for end in sorted(sentence_ends(words)):
        spans.append((start, end))
        start = end + 1
    return spans


def false_starts(words):
    """A sentence said again right away (whole or as a restart): the earlier take is the false start. Pure."""
    plain = lambda a, b: [re.sub(r"[^a-z0-9']", "", w["w"].lower()) for w in words[a:b + 1]]
    spans = sentence_spans(words)
    out = []
    for (a, b), (x, y) in zip(spans, spans[1:]):
        first, second = plain(a, b), plain(x, y)[: b - a + 1]
        if len(first) >= 3 and difflib.SequenceMatcher(None, first, second, autojunk=False).ratio() >= 0.8:
            out.append([a, b])
    return out


def detect(payload):
    pid = payload["production_id"]
    with db() as c:
        words = json.loads(latest(c, pid, "transcript")[0].read_text())["words"]
        found = {"silences": latest(c, pid, "source")[1]["silences"], "false_starts": false_starts(words)}
        save_artifact(c, pid, "detect", "storyboard/detect-v{v}.json", found)
        advance(c, pid, "storyboard", false_starts=len(found["false_starts"]), silences=len(found["silences"]))
        return {"production_id": pid, **{k: len(v) for k, v in found.items()}}


# ---------- storyboard: the only AI step ----------

def schema():
    return json.loads((REPO / "schemas" / "curated.schema.json").read_text())


def locate_stamps(note, segments, words):
    """Turn a reviewer's [m:ss] stamps (time in the rendered video) into the spoken word they point at, so the note
    can be acted on in the transcript. Pure. A stamp past the end of the video is left as written."""
    def spot(m):
        t, clock = int(m[1]) * 60 + int(m[2]), 0.0
        for a, b in segments:
            if t < clock + (b - a):
                src = a + t - clock
                i = min(range(len(words)), key=lambda k: abs(words[k]["s"] - src))
                return f'{m[0][:-1]}, source word {i} "{words[i]["w"]}" at {words[i]["s"]:.1f}s]'
            clock += b - a
        return m[0]
    return re.sub(r"\[(\d+):(\d{2})\]", spot, note)


def storyboard_request(c, pid, previous_error=None):
    """Text only: words and timings. No frames or audio ever leave the machine."""
    words = json.loads(latest(c, pid, "transcript")[0].read_text())["words"]
    found = json.loads(latest(c, pid, "detect")[0].read_text())
    style = {k: v for k, v in style_registry.load(style_for(c, pid)).items() if k != "dir"}
    note = c.execute("SELECT notes FROM feedback WHERE production_id=%s AND decision='revise' ORDER BY created_at DESC LIMIT 1", (pid,)).fetchone()
    payload = {"words": [[i, w["w"], round(w["s"], 2), round(w["e"], 2)] for i, w in enumerate(words)], **found, "style": style,
               "aspect": "16:9" if format_of(c, pid) == LONG else "9:16", "max_broll": max_broll(format_of(c, pid))}
    if note and note[0]:
        try:  # the previous cut's clock is what the reviewer watched; if it can't be read the note goes as written
            payload["owner_note"] = locate_stamps(note[0], json.loads(latest(c, pid, "storyboard")[0].read_text())["segments"], words)
        except (RuntimeError, KeyError, ValueError):
            payload["owner_note"] = note[0]
    if previous_error:
        payload["previous_reply_rejected"] = previous_error[:500]
    system = (REPO / "prompts" / "storyboard.md").read_text().split(MARKER, 1)[1].strip()
    return {"system": system, "prompt": json.dumps(payload, ensure_ascii=False), "schema": api_schema(schema())}


NUMBER_WORDS = set("one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen "
                   "eighteen nineteen twenty thirty forty fifty sixty seventy eighty ninety hundred thousand million billion percent".split())


def names_and_numbers(words):
    starts = {a for a, _ in sentence_spans(words)}
    bare = lambda w: w.strip(".,;:!?\"'()")
    proper = {bare(w["w"]) for i, w in enumerate(words) if i not in starts and w["w"][:1].isupper()}
    return lambda i: bool(re.search(r"\d", words[i]["w"])) or bare(words[i]["w"]).lower() in NUMBER_WORDS or bare(words[i]["w"]) in proper


def check(reply, words):
    """Everything the schema cannot say. Raises ValueError with a reason Claude can act on."""
    style_registry.validate(reply, schema(), "storyboard")
    kept, last = set(), -1
    for k in reply["keep"]:
        if not last < k["first"] <= k["last"] < len(words):
            raise ValueError("keep ranges must be in order, not overlap and stay inside the transcript")
        last = k["last"]
        kept.update(range(k["first"], k["last"] + 1))
    h = reply["hook"]
    if (h["first"], h["last"]) not in sentence_spans(words) or not set(range(h["first"], h["last"] + 1)) <= kept:
        raise ValueError("hook must be exactly one whole sentence from the kept words")
    if not set(reply["emphasis"]) <= kept:
        raise ValueError("emphasis points at a word that is not kept")
    allowed = names_and_numbers(words)
    for x in reply["callouts"]:
        span = range(x["first"], x["last"] + 1)
        if not (0 < len(span) <= 3 and set(span) <= kept and all(allowed(i) for i in span)):
            raise ValueError("a callout must be 1 to 3 kept words that are numbers or names")
    for b in reply["broll"]:
        if b["word"] not in kept or not 1 <= len(b["query"].split()) <= 5:
            raise ValueError("each b-roll entry needs a kept word and a 1 to 5 word query")
    return kept


def timeline(words, kept, silences):
    """Source segments to keep, and every kept word on the new clock. Long silences between words are cut. Pure."""
    segments, groups, prev = [], [], None
    for i in sorted(kept):
        gap = prev is not None and words[i]["s"] - words[prev]["e"] > MAX_GAP_S and any(
            s < words[i]["s"] and e > words[prev]["e"] for s, e in silences)
        if prev is None or i != prev + 1 or gap:
            groups.append([])
        groups[-1].append(i)
        prev = i
    out, clock, end_before = {}, 0.0, 0.0
    for g in groups:
        a, b = g[0], g[-1]
        # pad, but never into a neighbouring word that was cut
        low = max(words[a - 1]["e"] if a else 0.0, end_before)
        start = max(min(low, words[a]["s"]), words[a]["s"] - PAD_S)
        end = words[b]["e"] + PAD_S
        if b + 1 < len(words):
            end = max(words[b]["e"], min(end, words[b + 1]["s"]))
        segments.append([round(start, 3), round(end, 3)])
        for i in g:
            out[i] = {"w": words[i]["w"], "s": round(words[i]["s"] - start + clock, 3), "e": round(words[i]["e"] - start + clock, 3)}
        clock += end - start
        end_before = end
    return segments, out, round(clock, 3)


def rules_storyboard(words, false_starts):
    """The edit when the Mac (and so Claude) is not available: everything except retakes, the first sentence as the
    headline, figures as callouts. Pauses are cut by timeline() as usual. Pure."""
    dropped = {i for a, b in false_starts for i in range(a, b + 1)}
    keep = []
    for i in range(len(words)):
        if i not in dropped:
            if keep and keep[-1]["last"] == i - 1:
                keep[-1]["last"] = i
            else:
                keep.append({"first": i, "last": i})
    hook = next((a, b) for a, b in sentence_spans(words) if not dropped & set(range(a, b + 1)))
    callouts = [{"first": i, "last": i} for i, w in enumerate(words) if i not in dropped and re.search(r"\d", w["w"])]
    return {"keep": keep, "hook": {"first": hook[0], "last": hook[1]}, "emphasis": [], "callouts": callouts[:8],
            "caption_style": "karaoke", "broll": []}


def server_storyboard(payload):
    pid = payload["production_id"]
    with db() as c:
        if c.execute("SELECT status FROM productions WHERE id=%s FOR UPDATE", (pid,)).fetchone()[0] != "storyboard":
            return {"production_id": pid, "skipped": "not waiting for a storyboard"}
        words = json.loads(latest(c, pid, "transcript")[0].read_text())["words"]
        found = json.loads(latest(c, pid, "detect")[0].read_text())
        return apply_storyboard(c, pid, json.dumps(rules_storyboard(words, found["false_starts"])), by="rules")


def apply_storyboard(c, pid, text, by="claude"):
    import speech  # numpy: only the VM needs it
    transcript = json.loads(latest(c, pid, "transcript")[0].read_text())
    words = transcript["words"]
    reply = json.loads(text)
    kept = check(reply, words)
    segments, new, total = timeline(words, kept, json.loads(latest(c, pid, "detect")[0].read_text())["silences"])
    if total < 1:
        raise ValueError("almost nothing is kept")
    span = lambda a, b: [new[i] for i in range(a, b + 1)]
    h = reply["hook"]
    board = {"production_id": pid, "version": "curated-1", "edited_by": by, "segments": segments, "duration_s": total,
             "caption_style": reply["caption_style"],
             "hook": {"text": " ".join(w["w"] for w in span(h["first"], h["last"])), "start": new[h["first"]]["s"]},
             "emphasis": [new[i]["s"] for i in reply["emphasis"]],
             "callouts": [{"text": " ".join(w["w"] for w in span(x["first"], x["last"])).strip(".,;:!?"), "start": new[x["first"]]["s"]}
                          for x in reply["callouts"]],
             "broll": [{"at_s": new[b["word"]]["s"], "query": b["query"][:60]} for b in reply["broll"]],
             "keep": reply["keep"], "reply": reply}  # the reply is kept so the timeline editor can start from it
    timed = [new[i] for i in sorted(new)]
    said = " ".join(w["w"] for w in timed)
    cues = speech.hold(speech.cues([(w["w"], w["s"], w["e"]) for w in timed]), total)
    save_artifact(c, pid, "storyboard", "storyboard/storyboard-v{v}.json", board)
    save_artifact(c, pid, "words", "subtitles/words-v{v}.json", timed)
    save_artifact(c, pid, "script", "script/script-v{v}.txt", said, {"text": said, "words": len(timed), "from": "speaker"})
    save_artifact(c, pid, "srt", "subtitles/captions-v{v}.srt",
                  "\n".join(f"{i}\n{speech.ts(s, ',')} --> {speech.ts(e, ',')}\n{t}\n" for i, (t, s, e) in enumerate(cues, 1)))
    save_artifact(c, pid, "vtt", "subtitles/captions-v{v}.vtt",
                  "WEBVTT\n\n" + "\n".join(f"{speech.ts(s, '.')} --> {speech.ts(e, '.')}\n{t}\n" for t, s, e in cues))
    advance(c, pid, "assets", kept_words=len(timed), cut_words=len(words) - len(timed), duration_s=total)
    return {"production_id": pid, "duration_s": total, "segments": len(segments)}


# ---------- timeline editor (a person's reply, same checks as Claude's) ----------

def editor_state(c, pid):
    """Words and the current cut decisions for the dashboard's timeline. editable is False for boards made before the reply was kept."""
    status, source = c.execute("SELECT status, source FROM productions WHERE id=%s", (pid,)).fetchone() or (None, None)
    if source in (None, "auto"):
        raise ValueError("only curated videos have a timeline")
    board = json.loads(latest(c, pid, "storyboard")[0].read_text())
    words = json.loads(latest(c, pid, "transcript")[0].read_text())["words"]
    return {"status": status, "editable": status == "awaiting_review" and "reply" in board, "duration_s": board["duration_s"],
            "segments": board["segments"], "words": [[i, w["w"], round(w["s"], 2), round(w["e"], 2)] for i, w in enumerate(words)],
            "reply": board.get("reply"), "max_broll": max_broll(format_of(c, pid)),
            "sentences": sentence_spans(words), "callout_ok": [i for i in range(len(words)) if names_and_numbers(words)(i)]}


def fix_words(words, fixes):
    """A copy of the transcript words with a person's typo fixes applied. Pure. Only the text changes, never the count or timing."""
    if len(fixes) > 60:
        raise ValueError("too many word fixes at once")
    out = [dict(w) for w in words]
    for k, text in fixes.items():
        i, text = int(k), no_dashes(" ".join(text.split()))
        if not 0 <= i < len(out) or not 1 <= len(text) <= 40 or re.search("[<>]", text):
            raise ValueError(f"word {k} cannot be changed to {text!r}: use 1 to 40 characters without < or >")
        out[i]["w"] = text
    return out


def edit_storyboard(c, pid, reply, actor, fixes=None):
    """Apply a person's edit: validated like Claude's reply, saved as new artifact versions (nothing is overwritten),
    then the normal pipeline re-renders it. Refused unless the video is waiting for review and nothing is running."""
    row = c.execute("SELECT status, source FROM productions WHERE id=%s FOR UPDATE", (pid,)).fetchone()
    if not row or row[1] == "auto" or row[0] != "awaiting_review":
        raise ValueError("only a curated video that is waiting for review can be edited")
    if c.execute("SELECT 1 FROM jobs WHERE payload->>'production_id'=%s AND status='running'", (pid,)).fetchone():
        raise ValueError("a job is running for this video; try again shortly")
    if fixes:  # a new transcript version: the old one stays, and later edits start from the fixed words
        path, meta = latest(c, pid, "transcript")
        t = json.loads(path.read_text())
        t["words"] = fix_words(t["words"], fixes)
        save_artifact(c, pid, "transcript", "subtitles/transcript-v{v}.json", t, meta)
    result = apply_storyboard(c, pid, json.dumps(reply), by=actor)
    event(c, actor, "production", pid, "curated_timeline_edit", {**info(c, pid), "actor": actor, "keep": len(reply["keep"]), "fixes": len(fixes or {})})
    return result


# ---------- assets: optional B-roll ----------

def assets(payload):
    pid = payload["production_id"]
    with db() as c:
        board = json.loads(latest(c, pid, "storyboard")[0].read_text())
        fmt = format_of(c, pid)
        category = c.execute("SELECT ch.strategy->>'pixabay_category' FROM productions p JOIN channels ch ON ch.id=p.channel_id "
                             "WHERE p.id=%s", (pid,)).fetchone()[0]
        used, picked, busy = set(), [], 3.0  # the speaker owns the first seconds
        for n, b in enumerate(board["broll"][:max_broll(fmt)], 1):
            if b["at_s"] < busy or b["at_s"] > board["duration_s"] - 1.5:
                continue
            try:  # relevant_only: no matching footage means no B-roll, never a stand-in
                clip = stock_clip(c, pid, {"scene": n, "asset_query": b["query"]}, used, 3.0, category, (), relevant_only=True, wide=fmt == LONG)
            except Exception as e:  # optional: a missing key or an outage must not stop the video
                event(c, "pipeline", "production", pid, "broll_skipped", {**info(c, pid), "error": str(e)[:200]})
                break
            if clip:
                dur = round(min(3.0, board["duration_s"] - b["at_s"]), 3)
                picked.append({"at_s": b["at_s"], "dur": dur, "kind": f"scene{n:02d}_video"})
                busy = b["at_s"] + dur + 2.0
        save_artifact(c, pid, "broll", "assets/broll-v{v}.json", picked)
        advance(c, pid, "rendering", broll=len(picked))
        return {"production_id": pid, "broll": len(picked)}


# ---------- render (emeruth and the Mac run the same code) ----------

def render_inputs(c, pid):
    from remote import file_ref
    board = json.loads(latest(c, pid, "storyboard")[0].read_text())
    cfg = frame(c.execute("SELECT value FROM settings WHERE key='render'").fetchone()[0], format_of(c, pid))
    brand = c.execute("SELECT ch.strategy->'brand' FROM productions p JOIN channels ch ON ch.id=p.channel_id WHERE p.id=%s", (pid,)).fetchone()[0]
    style = style_registry.load(style_for(c, pid))
    broll = [{**b, "file": file_ref(c, pid, b["kind"])} for b in json.loads(latest(c, pid, "broll")[0].read_text())]
    return {"curated": True, "production_id": pid, "render": cfg, "brand": brand, "style_id": style["id"], "palette": style["palette"],
            "style_def": {k: v for k, v in style.items() if k != "dir"},
            "fonts": style["fonts"], "board": board, "words": json.loads(latest(c, pid, "words")[0].read_text()),
            "source": file_ref(c, pid, "source"), "broll": broll}


def motion_plan(inputs):
    """The style's Blender layer for a talking head (the Mac renders it): hook headline above the face, count-ups and
    callouts below it, the style's transitions on cuts. Captions stay in the ASS layer."""
    style = inputs.get("style_def") or style_registry.load(inputs["style_id"])  # style_def: a style the Mac does not have in its own folder
    board, total = inputs["board"], inputs["board"]["duration_s"]
    starts, clock = [0.0], 0.0
    for a, b in board["segments"][:-1]:
        clock += b - a
        if clock - starts[-1] >= style["shot_length_s"]["min"] and total - clock >= 1:  # not on every jump cut
            starts.append(round(clock, 3))
    moves, transitions = style.get("camera_moves", ["static"]), style["transitions"]
    scenes = [{"scene": i + 1, "start": a, "end": b, "camera": moves[i % len(moves)],
               "transition": transitions[(i - 1) % len(transitions)] if i else "cut"}
              for i, (a, b) in enumerate(zip(starts, starts[1:] + [total]))]
    luma = lambda h: int(h[1:3], 16) * 0.2126 + int(h[3:5], 16) * 0.7152 + int(h[5:7], 16) * 0.0722
    palette = dict(style["palette"])
    if luma(palette["text"]) < 128:  # dark lettering is for flat backgrounds; over a camera picture use the light colour
        palette["text"], palette["bg"] = palette["bg"], palette["text"]
    hook = board["hook"]
    said = [w for w in inputs["words"] if w["s"] >= hook["start"]][: len(hook["text"].split())]
    text = [{"start": said[0]["s"], "end": round(min(total, said[-1]["e"] + 0.8), 3),
             "animation": "pop-in" if {"pop-in", "label-pop"} & set(style["text_animations"]) else "fade-up",
             "words": [{"w": clean(w["w"].upper()), "s": w["s"], "e": w["e"]} for w in said]}]
    counters, callouts, busy = [], [], 0.0
    for x in board["callouts"]:
        at = x["start"]
        if at < busy or at >= total:
            continue
        num = number_value(x["text"])
        busy = round(at + (2.2 if num else 1.8), 3)
        if num:
            value, suffix, dollar = num
            counters.append({"start": at, "end": round(min(busy, total), 3), "value": value, "decimals": 1 if value % 1 else 0,
                             "prefix": "$" if dollar else "", "suffix": suffix})
        else:
            callouts.append({"start": at, "end": round(min(at + 1.6, total), 3), "text": clean(x["text"].upper())})
    width, height = inputs["render"]["width"], inputs["render"]["height"]
    layout = ({"hook_y": 170, "hook_px": 110, "hook_max_px": 250, "counter_y": 800, "counter_px": 220, "callout_y": 780} if width > height
              else {"hook_y": 360, "hook_px": 150, "hook_max_px": 420, "counter_y": 1220, "counter_px": 280, "callout_y": 1180})
    return {"version": 1, "style": inputs["style_id"], "width": width, "height": height, "fps": 30, "duration_s": total,
            "engine": style["render_engine"], "palette": palette, "fonts": style["fonts"],
            "block_highlight": "block-highlight" in style["text_animations"], "scenes": scenes, "text": text,
            "counters": counters, "callouts": callouts, "layout": layout}


def captions(inputs, headline=True):
    """Karaoke or plain captions; with headline, also the hook and callouts (when there is no Blender layer)."""
    cfg, board, pal = inputs["render"], inputs["board"], inputs["palette"]
    brand = {**(inputs["brand"] or {}), "accent": pal["accent"] if board["caption_style"] == "karaoke" else "#FFFFFF"}
    timed = [(w["w"], w["s"], w["e"]) for w in inputs["words"]]
    ass = ass_subtitles(caption_groups(timed, skip_hook=False), brand, cfg, emphasis=set(board["emphasis"]))
    wide = cfg["width"] > cfg["height"]
    head_v, call_v, head_chars, call_chars = (60, 280, 36, 24) if wide else (230, 620, 18, 14)
    style = (f"Style: Head,{inputs['fonts']['display']},104,&H00FFFFFF,&H00FFFFFF,&H00000000,&H80000000,-1,0,0,0,100,100,0,0,1,6,2,8,60,60,{head_v},1\n"
             f"Style: Call,{inputs['fonts']['display']},120,{bgr(pal['accent'])},&H00FFFFFF,&H00000000,&H80000000,-1,0,0,0,100,100,0,0,1,7,2,8,60,60,{call_v},1\n")
    ass = ass.replace("\n[Events]", style + "\n[Events]", 1)
    pop = r"{\fad(120,120)}"

    def lines(text, width):
        words = clean(text.upper()).split()
        rows = {}
        for w, row in zip(words, wrap_lines(words, width)):
            rows.setdefault(row, []).append(w)
        return r"\N".join(" ".join(rows[k]) for k in sorted(rows))

    if not headline:
        return ass
    hook = board["hook"]
    hook_end = min(hook["start"] + 3.5, board["duration_s"])
    ass += f"Dialogue: 2,{ass_time(hook['start'])},{ass_time(hook_end)},Head,,0,0,0,,{pop}{lines(hook['text'], head_chars)}\n"
    busy = 0.0
    for x in board["callouts"]:
        if x["start"] < busy:
            continue
        busy = x["start"] + 1.8
        ass += f"Dialogue: 2,{ass_time(x['start'])},{ass_time(min(busy, board['duration_s']))},Call,,0,0,0,,{pop}{lines(x['text'], call_chars)}\n"
    return ass


SFX_TRIM_DB = 4   # effects sit under a speaker who is already normalised to -14 LUFS


def sfx_cues(inputs):
    """Effects for a talking head, as [(kind, seconds)]: a hit on the headline, a whoosh into each new look, a pop on each
    callout or count-up. Pure. Switched off by settings.render.sfx = false."""
    if inputs["render"].get("sfx", True) is False or not (inputs.get("style_def") or inputs.get("style_id")):
        return []
    plan, total = motion_plan(inputs), inputs["board"]["duration_s"]
    cues = [("sfx_hit", inputs["board"]["hook"]["start"])]
    cues += [("sfx_whoosh", max(s["start"] - 0.15, 0)) for s in plan["scenes"][1:]]
    cues += [("sfx_pop", x["start"]) for x in (*plan["counters"], *plan["callouts"])]
    return [(k, round(t, 3)) for k, t in sorted(cues, key=lambda c: c[1]) if 0 <= t < total - 0.2][:80]


def compose(work, inputs, files, encoder_args, fonts_dir=None, overlay=None):
    """Cut the clean source to the kept segments, lay B-roll over it, burn the text. files: {"source", "broll<i>"}.
    overlay: folder of the Blender layer's transparent PNG frames, or None."""
    cfg, board = inputs["render"], inputs["board"]
    W, H, fps, total = cfg["width"], cfg["height"], cfg["fps"], board["duration_s"]
    (work / "subs.ass").write_text(captions(inputs, headline=overlay is None))
    fonts = ""
    if fonts_dir:
        shutil.copytree(fonts_dir, work / "fonts", dirs_exist_ok=True)
        fonts = ":fontsdir=fonts"
    # One segment at a time: opening them all at once costs gigabytes on a 10 minute upload with hundreds of cuts.
    names, clock = [], 0.0
    for i, (s, e) in enumerate(board["segments"]):
        # frames are counted on the running clock, so rounding never adds up and captions stay in sync
        frames, clock = round((clock + e - s) * fps) - round(clock * fps), clock + e - s
        if frames < 1:
            continue
        names.append(f"cut{i:04d}.mov")
        run(["ffmpeg", "-y", "-loglevel", "error", "-ss", f"{s:.3f}", "-i", str(files["source"]), "-t", f"{frames / fps:.4f}",
             "-af", f"afade=t=in:d=0.015,afade=t=out:st={max(e - s - 0.015, 0):.3f}:d=0.015,apad", "-frames:v", str(frames),
             "-c:v", "libx264", "-preset", "veryfast", "-crf", "14", "-c:a", "pcm_s16le", str(work / names[-1])], timeout=600)
    (work / "cuts.txt").write_text("".join(f"file '{x}'\n" for x in names))
    cmd = ["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", "cuts.txt"]
    graph, n, video = [], 1, "0:v"
    for j, b in enumerate(inputs["broll"]):
        cmd += ["-stream_loop", "-1", "-t", f"{b['dur']:.3f}", "-i", str(files[f"broll{j}"])]
        graph.append(f"[{n + j}:v]{footage_filter(files[f'broll{j}'], 2, W, H, fps)},setpts=PTS-STARTPTS+{b['at_s']:.3f}/TB[b{j}]")
        graph.append(f"[{video}][b{j}]overlay=eof_action=pass:enable='between(t,{b['at_s']:.3f},{b['at_s'] + b['dur']:.3f})'[o{j}]")
        video = f"o{j}"
    if overlay:
        cmd += ["-framerate", str(fps), "-i", str(overlay / "%05d.png")]
        graph.append(f"[{video}][{n + len(inputs['broll'])}:v]overlay=eof_action=pass:format=auto[motion]")
        video = "motion"
    graph.append(f"[{video}]ass=subs.ass{fonts},format=yuv420p[vout]")
    cues = sfx_cues(inputs)
    if cues:  # the speaker as recorded, then licensed CC0 SFX from manifest (with synth fallback)
        import shutil
        import sound
        base = 1 + len(inputs["broll"]) + (1 if overlay else 0)
        sfx_files = {}
        for kind in dict.fromkeys(k for k, _ in cues):
            lib = sound.library_sfx(inputs.get("production_id", "curated"), kind)
            if lib:
                dst = work / f"{kind}{lib.suffix.lower()}"
                shutil.copy2(lib, dst)
                sfx_files[kind] = dst.name
            else:
                sound.synth(*sound.SFX[kind][:2], work / f"{kind}.wav")
                sfx_files[kind] = f"{kind}.wav"
        mix = ["[voice]"]
        graph.append("[0:a]loudnorm=I=-14:TP=-1.5:LRA=11,aresample=48000,aformat=channel_layouts=stereo[voice]")
        for i, (kind, at) in enumerate(cues):
            cmd += ["-i", sfx_files[kind]]
            graph.append(f"[{base + i}:a]aformat=channel_layouts=stereo,volume={sound.SFX[kind][2] - SFX_TRIM_DB}dB,adelay={round(at * 1000)}:all=1[sfx{i}]")
            mix.append(f"[sfx{i}]")
        graph.append(f"{''.join(mix)}amix=inputs={len(mix)}:duration=first:normalize=0,aresample=192000,alimiter=limit=0.794:level=disabled,aresample=48000[aout]")
    else:
        graph.append("[0:a]loudnorm=I=-14:TP=-1.5:LRA=11,aresample=192000,alimiter=limit=0.794:level=disabled,aresample=48000[aout]")
    out = work / "final.mp4"
    run(cmd + ["-filter_complex", ";".join(graph), "-map", "[vout]", "-map", "[aout]", "-t", f"{total:.3f}", "-r", str(fps), *encoder_args,
               "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", out.name], timeout=3600, cwd=work)
    return out


def render(payload):
    """The VM renderer (used when the Mac does not take render jobs)."""
    pid = payload["production_id"]
    with db() as c:
        inputs = render_inputs(c, pid)
        project = WORK / "curated" / pid / "render"
        project.mkdir(parents=True, exist_ok=True)
        path_of = lambda aid: c.execute("SELECT path FROM artifacts WHERE id=%s", (aid,)).fetchone()[0]
        files = {"source": path_of(inputs["source"]["id"]), **{f"broll{i}": path_of(b["file"]["id"]) for i, b in enumerate(inputs["broll"])}}
        cfg = inputs["render"]
        out = compose(project, inputs, files, ["-c:v", "libx264", "-preset", cfg["preset"], "-crf", str(cfg["crf"]),
                                               "-maxrate", "8M", "-bufsize", "16M", "-threads", "4"])
        _, v = save_artifact(c, pid, "render", "renders/final-v{v}.mp4", out.read_bytes(), {"renderer": "vm", "style": inputs["style_id"]})
        shutil.rmtree(project)
        advance(c, pid, "video_qa", render_version=v)
        return {"production_id": pid, "version": v}


# ---------- media QA: only a broken file fails; everything else is a warning for the reviewer ----------

def warnings_for(m, cfg, source_meta):
    q = cfg["qa"]
    out = []
    if m["lufs"] is None or not q["lufs_min"] <= m["lufs"] <= q["lufs_max"]:
        out.append(f"Loudness is {m['lufs']} LUFS (expected about -14)")
    if m["true_peak_db"] is None or m["true_peak_db"] > q["true_peak_max"]:
        out.append(f"True peak is {m['true_peak_db']} dB")
    if m["max_black_s"] > q["max_black_s"]:
        out.append(f"Dark or black frames for {m['max_black_s']} s")
    if (m["width"], m["height"]) != (cfg["width"], cfg["height"]):
        out.append(f"Odd size: {m['width']}x{m['height']}")
    wide = cfg["width"] > cfg["height"]
    if source_meta and abs(source_meta["source_width"] / source_meta["source_height"] - cfg["width"] / cfg["height"]) > 0.02:
        out.append(f"The upload was {source_meta['source_width']}x{source_meta['source_height']}, not {'16:9: black bars were added' if wide else '9:16: it was centre-cropped'}")
    if m["duration_s"] < 10:
        out.append(f"Short clip: {m['duration_s']} s")
    return out


def video_qa(payload):
    pid = payload["production_id"]
    with db() as c:
        cfg = frame(c.execute("SELECT value FROM settings WHERE key='render'").fetchone()[0], format_of(c, pid))
        mp4, _ = latest(c, pid, "render")
        name = info(c, pid)["file"]
        try:
            probe = json.loads(run(["ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", str(mp4)], timeout=60).stdout)
            ebur = run(["ffmpeg", "-nostats", "-i", str(mp4), "-af", "ebur128=peak=true", "-f", "null", "-"]).stderr
            vid = run(["ffmpeg", "-nostats", "-i", str(mp4), "-vf", "blackdetect=d=0.3:pix_th=0.02", "-an", "-f", "null", "-"]).stderr
            m = parse_qa(probe, ebur, vid, "")
        except (RuntimeError, KeyError, ValueError, subprocess.TimeoutExpired) as e:
            raise RuntimeError(f"{name}: the render is corrupt: {str(e)[:300]}")
        if not (m["has_audio"] and m["duration_s"] > 0.5 and m["width"]):
            raise RuntimeError(f"{name}: the render has no audio, picture or duration")
        source = c.execute("SELECT meta FROM artifacts WHERE production_id=%s AND kind='source' ORDER BY version DESC LIMIT 1", (pid,)).fetchone()
        transcript = c.execute("SELECT meta->'warnings' FROM artifacts WHERE production_id=%s AND kind='transcript' ORDER BY version DESC LIMIT 1",
                               (pid,)).fetchone()
        warnings = warnings_for(m, cfg, source and source[0]) + (transcript[0] if transcript else [])
        if c.execute("SELECT source FROM productions WHERE id=%s", (pid,)).fetchone()[0] == "video" \
                and json.loads(latest(c, pid, "storyboard")[0].read_text()).get("edited_by") == "rules":
            warnings.append("Edited by simple server rules because the Mac renderer was off or away. "
                            "For Claude's edit, switch it on and choose Revise.")
        render_id = c.execute("SELECT id FROM artifacts WHERE production_id=%s AND kind='render' ORDER BY version DESC LIMIT 1", (pid,)).fetchone()[0]
        c.execute("INSERT INTO qa_reports (production_id, render_artifact, passed, score, checks) VALUES (%s,%s,true,%s,%s)",
                  (pid, render_id, 100 if not warnings else 80,
                   json.dumps({"measurements": m, "checks": {"playable": True, "audio_present": True}, "warnings": warnings})))
        if warnings:
            event(c, "pipeline", "production", pid, "curated_warnings", {**info(c, pid), "warnings": warnings})
        video_upload = c.execute("SELECT source FROM productions WHERE id=%s", (pid,)).fetchone()[0] == "video"
        at = json.loads(latest(c, pid, "storyboard")[0].read_text())["hook"]["start"] + 1.0 if video_upload else hook_time(
            json.loads(latest(c, pid, "words")[0].read_text()))
        thumbnail(c, pid, at, 1280 if format_of(c, pid) == LONG else 720)
        advance(c, pid, "metadata", warnings=len(warnings))
        return {"production_id": pid, "warnings": warnings}


# ---------- metadata: deterministic, from the speaker's or writer's own words ----------

def short_title(text, limit=70):
    words, out = no_dashes(text).rstrip(".,;:!?").split(), ""
    for w in words:
        if len(out) + len(w) + 1 > limit:
            break
        out = f"{out} {w}".strip()
    return out or text[:limit]


def metadata(payload):
    pid = payload["production_id"]
    with db() as c:
        text = latest(c, pid, "script")[0].read_text()
        ch_name, slug, source, strategy = c.execute("SELECT ch.name, ch.slug, p.source, ch.strategy FROM productions p JOIN channels ch ON ch.id=p.channel_id "
                                                    "WHERE p.id=%s", (pid,)).fetchone()
        sentences = re.split(r"(?<=[.!?])\s+", text.strip())
        hook = sentences[0]
        if source == "video":
            hook = json.loads(latest(c, pid, "storyboard")[0].read_text())["hook"]["text"]
        long = format_of(c, pid) == LONG
        tags = list(dict.fromkeys(["#" + re.sub(r"[^A-Za-z0-9]", "", slug), *([] if long else ["#shorts"])]))
        creators = [r[0] for r in c.execute("SELECT DISTINCT a.attribution FROM assets a JOIN production_assets pa ON pa.asset_id=a.id "
                                            "JOIN productions p ON p.id=pa.production_id "
                                            "WHERE pa.production_id=%s AND p.visuals IS DISTINCT FROM 'blender'", (pid,))]  # a Blender redo shows none of it
        lines = [no_dashes(" ".join(sentences[:2]))]
        if source == "script":
            lines.append("Narration: AI voice (Kokoro).")
        if creators:
            lines.append("Footage from Pixabay: " + "; ".join(x.replace(" on Pixabay", "") for x in creators) + ".")
        title = short_title(hook)
        lines, tags = captions_mod.apply(text, lines, tags, captions_mod.rules(strategy))  # the niche's keyword and hashtag rules
        meta = {"title": title, "title_options": [title], "description": "\n\n".join([*lines, *([" ".join(tags)] if tags else [])]), "hashtags": tags,
                "category": "Education", "made_for_kids": False, "synthetic_media_disclosure": False, "channel": ch_name, "generated": True, "format": LONG if long else "short-9x16"}
        save_artifact(c, pid, "metadata", "metadata/youtube-v{v}.json", meta)
        advance(c, pid, "staging", title=title)
        return {"production_id": pid, "title": title}


def edit_metadata(c, pid, title, description, actor):
    row = c.execute("SELECT status, source FROM productions WHERE id=%s FOR UPDATE", (pid,)).fetchone()
    if not row or row[1] == "auto" or row[0] != "awaiting_review":
        raise ValueError("only a curated video that is waiting for review can be edited")
    meta = json.loads(latest(c, pid, "metadata")[0].read_text())
    meta.update(title=no_dashes(" ".join(title.split()))[:100], description=description.strip()[:4900], generated=False)
    if not meta["title"] or re.search("[<>]", meta["title"] + meta["description"]):
        raise ValueError("a title is needed, without < or >")
    meta["title_options"] = [meta["title"]]
    save_artifact(c, pid, "metadata", "metadata/youtube-v{v}.json", meta)  # a new hash: approval binds to this version
    event(c, actor, "production", pid, "metadata_edited", {**info(c, pid), "title": meta["title"]})
    return {"production_id": pid, "title": meta["title"]}
