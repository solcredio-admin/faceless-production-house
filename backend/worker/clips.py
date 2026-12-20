"""Phase 12: Shorts cut from our own episodes.

When an episode is out, spawn() measures it once and starts 3 child productions from different chapters; when its 7-day
retention curve is in, up to 3 more from the parts viewers stayed for. A child takes whole scenes of the episode's script
and then runs the normal Shorts pipeline, so it is narrated, drawn and captioned for 9:16 instead of cropped.
"""
import json, re
from datetime import date

from psycopg.types.json import Jsonb

from production import NUM, WORK, db, latest, save_artifact, set_status, specificity
from render import scene_times

MIN_S, MAX_S, PER_WAVE, MAX_CARD_WORDS = 20, 58, 3, 12
# A Short may not open by pointing back at something its viewer never heard.
LEANS_BACK = re.compile(r"^(but|and|so|then|this|that|these|those|it|its|they|their|he|she|his|her|him|such|however|instead|also|yet|still|because|which|here|there|meanwhile|by then)\b", re.I)


def kept_watching(curve, start, end, total):
    """Retention inside a span against the whole curve: 1 is average. Pure. curve: [[share of the video, share watching]]."""
    inside = [w for x, w in curve if start / total <= x <= end / total]
    mean = sum(w for _, w in curve) / len(curve) if curve else 0
    return (sum(inside) / len(inside)) / mean if inside and mean else 1.0


def pick_clips(scenes, total_s, n, curve=(), taken=()):
    """Up to n spans [(first, last)] (scene positions) that stand alone as a Short: whole scenes of one chapter, 20 to 58 s,
    no overlap with each other or with taken. Different chapters go first. Pure.
    scenes: [{"narration", "chapter", "start", "end", "energy"}]"""
    loud = [s["energy"] for s in scenes if s.get("energy")]
    mean = sum(loud) / len(loud) if loud else 0
    found = []
    for a, first in enumerate(scenes):
        if LEANS_BACK.match(first["narration"].strip()):
            continue
        for b in range(a, len(scenes)):
            span = scenes[a:b + 1]
            length = span[-1]["end"] - first["start"]
            if span[-1]["chapter"] != first["chapter"] or length > MAX_S:
                break
            if length < MIN_S:
                continue
            text = " ".join(s["narration"] for s in span)
            opening = re.split(r"(?<=[.!?])\s", first["narration"])[0]
            score = min(specificity(text), 12) / 12
            score += 0.6 * ("?" in opening) + 0.3 * bool(NUM.search(opening))
            score += 0.5 * (sum(s["energy"] for s in span) / len(span) / mean) if mean else 0
            score += 2.0 * kept_watching(curve, first["start"], span[-1]["end"], total_s) if curve else 0
            score -= abs(length - 38) / 60   # long enough for one idea, short enough to finish
            found.append((score, a, b))
    out, used = [], list(taken)
    for fresh in (True, False):
        for _, a, b in sorted(found, reverse=True):
            if len(out) == n:
                break
            if any(a <= y and x <= b for x, y in used) or (fresh and any(scenes[x]["chapter"] == scenes[a]["chapter"] for x, _ in out)):
                continue
            out.append((a, b))
            used.append((a, b))
    return sorted(out)


def analyse(c, pid):
    """Everything later waves need from an episode, kept in the database: its local files are cleaned up after a few days."""
    import soundfile as sf
    board = json.loads(latest(c, pid, "storyboard")[0].read_text())
    words = json.loads(latest(c, pid, "words")[0].read_text())
    wav, nmeta = latest(c, pid, "narration")
    audio_s = float(nmeta["duration_s"])
    audio, rate = sf.read(str(wav), dtype="float32")
    scenes = []
    for sc, (s, e) in zip(board["scenes"], scene_times(board["scenes"], words, audio_s)):
        part = audio[int(s * rate):int(e * rate)]
        scenes.append({k: sc[k] for k in ("narration", "chapter", "asset_query", "keyword_query", "highlight_words") if k in sc}
                      | {"start": s, "end": e, "energy": round(float((part ** 2).mean() ** 0.5), 5) if len(part) else 0.0})
    return {"scenes": scenes, "duration_s": audio_s, "chapters": board["chapters"],
            "factsheet": json.loads(latest(c, pid, "factsheet")[0].read_text())}


def used_spans(c, parent):
    """Every part of an episode its clips show or were moved away from, so a refused part never comes back."""
    rows = c.execute("SELECT clip FROM productions WHERE parent_id=%s", (parent,)).fetchall()
    return [tuple(x) for (clip,) in rows if clip for x in [(clip["first"], clip["last"]), *clip.get("tried", [])]]


def spawn(payload):
    """Start the children of one wave. The event makes a wave run once, also when it finds nothing worth cutting."""
    pid, wave = payload["production_id"], int(payload["wave"])
    with db() as c:
        ch, tid, persona, speed, style, formula, known = c.execute(
            "SELECT channel_id, topic_id, persona, voice_speed, style, formula_id, clip FROM productions WHERE id=%s FOR UPDATE", (pid,)).fetchone()
        if c.execute("SELECT 1 FROM events WHERE entity='production' AND entity_id=%s AND action='clips_cut' AND detail->>'wave'=%s", (pid, str(wave))).fetchone():
            return {"skipped": "this wave was cut before"}
        if not known:
            known = analyse(c, pid)
            c.execute("UPDATE productions SET clip=%s WHERE id=%s", (Jsonb(known), pid))
        pub_row = c.execute(
            "SELECT coalesce(pu.detail->>'title', t.title, ''), pu.url, "
            "(SELECT ms.metrics->'retention' FROM metrics_snapshots ms WHERE ms.publication_id=pu.id AND ms.age_bucket='7d') "
            "FROM publications pu JOIN platform_accounts pa ON pa.id=pu.platform_account_id "
            "JOIN productions p ON p.id=pu.production_id JOIN topics t ON t.id=p.topic_id "
            "WHERE pu.production_id=%s AND pa.platform='youtube' AND pu.status='published'", (pid,)).fetchone()
        if not pub_row:
            return {"skipped": "episode is not published on youtube"}
        title, url, curve = pub_row
        made = []
        for a, b in pick_clips(known["scenes"], known["duration_s"], PER_WAVE, curve or (), used_spans(c, pid)):
            today = date.today()
            kid = f"P-{today:%Y-%m}-{c.execute('SELECT nextval(%s)', ('production_seq',)).fetchone()[0]:04d}"
            c.execute("INSERT INTO productions (id, channel_id, topic_id, format, template, persona, voice_speed, status, storage_path, style, formula_id, parent_id, clip) "
                      "VALUES (%s,%s,%s,'short-9x16','clip',%s,%s,'scripting',%s,%s,%s,%s,%s)",
                      (kid, ch, tid, persona, speed, str(WORK / "projects" / f"{today:%Y}" / f"{today:%m}" / kid), style, formula, pid,
                       Jsonb({"first": a, "last": b, "wave": wave, "parent_title": title, "parent_url": url})))
            set_status(c, kid, "scripting", {"clip_of": pid, "scenes": [a, b]})
            made.append(kid)
        c.execute("INSERT INTO events (actor, entity, entity_id, action, detail) VALUES ('clip-engine','production',%s,'clips_cut',%s)",
                  (pid, Jsonb({"wave": wave, "made": made})))
        return {"production_id": pid, "wave": wave, "made": made}


def hook_card(scenes, chapters, first):
    """What the first three seconds show: the chapter's question when the clip opens that chapter, else a short opening
    sentence, else the chapter's title. Pure."""
    chapter = chapters[scenes[first]["chapter"]]
    opens = first == 0 or scenes[first - 1]["chapter"] != scenes[first]["chapter"]
    opening = re.split(r"(?<=[.!?])\s", scenes[first]["narration"])[0]
    for text in (chapter.get("question") if opens else None, opening, chapter["title"]):
        if text and len(text.split()) <= MAX_CARD_WORDS:
            return text
    return " ".join(chapter["title"].split()[:MAX_CARD_WORDS])


def cut(c, pid, may_move=False):
    """The script and storyboard stages of a clip: its scenes of the episode, word for word. Only the script stage may
    move to another part: a redo of the pictures or the voice keeps the words."""
    parent, clip, known = c.execute("SELECT p.parent_id, p.clip, e.clip FROM productions p JOIN productions e ON e.id=p.parent_id WHERE p.id=%s", (pid,)).fetchone()
    scenes, span = known["scenes"], (clip["first"], clip["last"])
    sent_back = may_move and c.execute("SELECT 1 FROM feedback f WHERE f.production_id=%s AND f.decision='revise' AND f.created_at > "
                          "(SELECT max(a.created_at) FROM artifacts a WHERE a.production_id=%s AND a.kind='script')", (pid, pid)).fetchone()
    if sent_back:  # the words are the episode's own, so another version means another part of it
        other = pick_clips(scenes, known["duration_s"], 1, taken=used_spans(c, parent))
        if not other:
            raise RuntimeError("no other part of the episode works as a Short: reject this clip")
        tried, span = [*clip.get("tried", []), list(span)], other[0]
        c.execute("UPDATE productions SET clip = clip || %s WHERE id=%s", (Jsonb({"first": span[0], "last": span[1], "tried": tried}), pid))
    part = scenes[span[0]:span[1] + 1]
    text = " ".join(s["narration"] for s in part)
    save_artifact(c, pid, "factsheet", "script/factsheet-v{v}.json", known["factsheet"])
    save_artifact(c, pid, "script", "script/script-v{v}.txt", text, {"text": text, "words": len(text.split()), "clip_of": parent, "scenes": list(span)})
    board = [{k: s[k] for k in ("narration", "asset_query", "keyword_query", "highlight_words") if k in s}
             | {"scene": i, "est_duration_s": round(s["end"] - s["start"], 1)} for i, s in enumerate(part, 1)]
    save_artifact(c, pid, "storyboard", "storyboard/storyboard-v{v}.json", {
        "production_id": pid, "scenes": board, "hook_card": hook_card(scenes, known["chapters"], span[0]), "funnel": {"title": clip["parent_title"]}})
    set_status(c, pid, "tts", {"clip_of": parent})
    return {"production_id": pid, "clip_of": parent, "words": len(text.split()), "scenes": len(board)}
