"""Phase 12: automated 16:9 episodes (5 to 10 minutes) on topics whose Short already did well.

cold open -> 3 to 5 chapters (question, mental model, narration) -> takeaway. The script is written one part at a time,
so the local model can do it inside its context; everything after the script is the normal pipeline in 16:9.
"""
import json, re

import llm
import packaging
import script_revision
from motion_plan import build_plan
from production import META, NUM, clean_script, latest, save_artifact, script_qa, set_status, split_sentences, style_for
from render import LONG, chapter_spans, credits, no_dashes, scene_times

OPENING, CLOSING = "Cold open", "The takeaway"
PART_ATTEMPTS = 3
MIN_FACTS = 24   # fewer lines than this cannot carry five minutes without padding
PLAN_FACTS = 45  # the local model's 8192 tokens are shared with every other call that runs at the same time

OUTLINE = {
    "type": "object", "additionalProperties": False, "required": ["cold_open", "chapters", "takeaway"],
    "properties": {
        "cold_open": {"type": "string"}, "takeaway": {"type": "string"},
        "chapters": {"type": "array", "minItems": 3, "maxItems": 5, "items": {
            "type": "object", "additionalProperties": False, "required": ["title", "question", "model", "facts"],
            "properties": {"title": {"type": "string"}, "question": {"type": "string"}, "model": {"type": "string"},
                           "facts": {"type": "array", "items": {"type": "integer"}}}}}}}
CHAPTER = {"type": "object", "additionalProperties": False, "required": ["narration"], "properties": {"narration": {"type": "string"}}}

# Shorts that did well with the audience and have no episode yet. %(min)s: 7-day score.
PROVEN = ("FROM productions p JOIN topics t ON t.id=p.topic_id JOIN publications pu ON pu.production_id=p.id "
          "JOIN metrics_snapshots ms ON ms.publication_id=pu.id AND ms.age_bucket='7d' "
          f"WHERE p.source='auto' AND p.parent_id IS NULL AND p.format<>'{LONG}' AND p.status='published' "
          f"AND NOT EXISTS (SELECT 1 FROM productions e WHERE e.topic_id=p.topic_id AND e.format='{LONG}') ")


def proven_topic(c, channel, cfg):
    """(topic id, channel, formula id) of the channel's best Short without an episode, or None."""
    return c.execute("SELECT t.id, t.channel_id, p.formula_id " + PROVEN + "AND p.channel_id=%s AND ms.score >= %s ORDER BY ms.score DESC LIMIT 1",
                     (channel, cfg["long"]["min_topic_audience_score"])).fetchone()


# ---------- script ----------

def _problems(text, sheet, cfg):
    """What is wrong with one part of the narration, as hints for the next attempt. Pure."""
    out = []
    stray = {n.replace(",", "") for n in NUM.findall(text)} - set(sheet["numbers"])
    if stray:
        out.append(f"remove numbers that are not on the fact sheet: {', '.join(sorted(stray))}")
    if META.search(text):
        out.append("never describe the video or what the viewer will learn")
    if any(p in text.lower() for p in cfg["banned_phrases"]):
        out.append("avoid stock video phrases")
    return out


def check_outline(d, sheet, cfg, max_hook):
    """The outline with clean text, or ValueError saying what to fix. Pure."""
    title = lambda s: no_dashes(clean_script(s)).strip(" .:;")
    out = {"cold_open": clean_script(d["cold_open"]), "takeaway": clean_script(d["takeaway"]),
           "chapters": [{"title": title(ch["title"]), "question": clean_script(ch["question"]), "model": clean_script(ch["model"]),
                         "facts": sorted({n for n in ch["facts"] if 1 <= n <= len(sheet["facts"])})} for ch in d["chapters"]]}
    bad = _problems(out["cold_open"] + " " + out["takeaway"], sheet, cfg)
    if not 3 <= len(out["chapters"]) <= 5:
        bad.append("write 3 to 5 chapters")
    if not 35 <= len(out["cold_open"].split()) <= 75:
        bad.append("cold_open must be 40 to 70 words")
    if len(re.split(r"(?<=[.!?])\s", out["cold_open"])[0].split()) > max_hook:
        bad.append(f"the first sentence of cold_open must be at most {max_hook} words")
    if not 35 <= len(out["takeaway"].split()) <= 100:   # YouTube ignores chapters under 10 seconds
        bad.append("takeaway must be 40 to 90 words")
    for i, ch in enumerate(out["chapters"], 1):
        if not 1 <= len(ch["title"].split()) <= 6:
            bad.append(f"chapter {i}: title must be 1 to 6 words")
        if not ch["question"].endswith("?") or not ch["model"]:
            bad.append(f"chapter {i}: needs a question ending in a question mark, and a mental model")
        if len(ch["facts"]) < 3:
            bad.append(f"chapter {i}: use at least 3 fact numbers")
    if bad:
        raise ValueError("; ".join(bad))
    return out


def _ask(c, cfg, system, prompt, schema, max_tokens, pid, accept):
    """One part, retried with the reason it was refused. -> (accepted value, attempts used)"""
    feedback = ""
    for attempt in range(1, PART_ATTEMPTS + 1):
        role = script_revision.effective_role(c, cfg)   # every attempt counts towards the daily cap on paid calls
        reply, _ = llm.complete(c, role, [{"role": "system", "content": system}, {"role": "user", "content": prompt + feedback}],
                                max_tokens=max_tokens, production_id=pid, task="long_script", schema=schema)
        c.commit()  # keep the ai_usage row
        try:
            return accept(packaging.reply_json(reply)), attempt
        except (AttributeError, KeyError, TypeError, ValueError) as e:
            feedback = f"\n\nYour previous reply was refused: {e}. Fix that and reply with the JSON again."
    raise RuntimeError(f"long script: no usable reply after {PART_ATTEMPTS} attempts ({feedback.strip()[:300]})")


def write(c, pid, sheet, cfg, profile, persona, guidance=(), angle=""):
    """-> (script text, chapters [{title, question, text}], checks). Raises when a part or the whole fails its checks."""
    if len(sheet["facts"]) < MIN_FACTS:
        raise RuntimeError(f"not enough source material for an episode on {sheet['topic']!r} ({len(sheet['facts'])} facts, {MIN_FACTS} needed)")
    size = cfg["long"]
    rules = ("Use ONLY the numbered facts. Never add a number, date or name that is not in them. Plain spoken English, full sentences. "
             "No headings, labels, emojis or stage directions. Never describe the video or what the viewer will learn. Never use em dashes or en dashes.")
    system = "You write gripping, accurate educational documentaries that make one idea at a time clear."
    if persona:
        system += f" Your voice: {persona['style']}."
    facts = "\n".join(f"[{i}] {f}" for i, f in enumerate(sheet["facts"][:PLAN_FACTS], 1))
    extra = (f"\nThis channel's point of view: {angle}" if angle else "") + "".join(f"\n- {g}" for g in guidance)
    outline, used = _ask(
        c, cfg, system,
        f"FACTS about \"{sheet['topic']}\":\n{facts}\n\nPlan a 5 to 10 minute episode. Reply with JSON:\n"
        f"- cold_open: 40 to 70 spoken words. The first sentence has at most {profile['max_hook_words']} words and opens a concrete curiosity gap; the rest raises the stakes without giving the answer.\n"
        "- chapters: 3 to 5, each building on the one before. title: 1 to 6 words. question: the one question it answers. "
        "model: the mental model or mechanism the viewer keeps. facts: the numbers of at least 3 facts it uses; do not reuse a fact across chapters.\n"
        f"- takeaway: 40 to 90 spoken words that join the chapters into one insight and answer the cold open.\n{rules}{extra}",
        OUTLINE, 1000, pid, lambda d: check_outline(d, sheet, cfg, profile["max_hook_words"]))
    attempts = used
    words = (size["target_words"] - len((outline["cold_open"] + " " + outline["takeaway"]).split())) // len(outline["chapters"])
    chapters = [{"title": OPENING, "question": None, "text": outline["cold_open"]}]
    plan = "; ".join(f"{i}. {ch['title']}" for i, ch in enumerate(outline["chapters"], 1))
    for i, ch in enumerate(outline["chapters"], 1):
        def accept(d):
            text = clean_script(d["narration"])
            bad, n = _problems(text, sheet, cfg), len(text.split())
            if not 0.75 * words <= n <= 1.3 * words:
                bad.append(f"it has {n} words, write about {words}")
            if "?" not in " ".join(re.split(r"(?<=[.!?])\s", text)[:2]):
                bad.append("ask the chapter's question in the first two sentences")
            if bad:
                raise ValueError("; ".join(bad))
            return text
        text, used = _ask(
            c, cfg, system,
            f"FACTS:\n" + "\n".join(f"[{n}] {sheet['facts'][n - 1]}" for n in ch["facts"]) +
            f"\n\nEpisode about \"{sheet['topic']}\". Chapters: {plan}. Write only chapter {i}, \"{ch['title']}\".\n"
            f"The narration before it ends with: \"{chapters[-1]['text'][-220:]}\"\n"
            f"Reply with JSON holding narration: about {words} spoken words. Ask this question in the first two sentences: {ch['question']} "
            f"Then explain this mental model with a concrete example: {ch['model']} End with a line that makes the next chapter necessary, not a summary.\n{rules}",
            CHAPTER, 1200, pid, accept)
        attempts += used
        chapters.append({"title": ch["title"], "question": ch["question"], "model": ch["model"], "text": text})
    chapters.append({"title": CLOSING, "question": None, "text": outline["takeaway"]})
    text = " ".join(" ".join(ch["text"].split()) for ch in chapters)
    ok, checks, stray = script_qa(text, sheet, cfg, 0, {**profile, "min_words": size["min_words"], "max_words": size["max_words"]})
    if not ok:
        raise RuntimeError(f"long script QA failed: {[k for k, v in checks.items() if not v]}, {len(text.split())} words {stray}")
    return text, chapters, checks, attempts


# ---------- titles, thumbnails, description ----------

def timestamps(spans):
    """YouTube chapters: the first at 0:00, one line each. spans: render.chapter_spans. Pure."""
    return "\n".join(f"{(0 if i == 0 else int(s)) // 60}:{(0 if i == 0 else int(s)) % 60:02d} {title}"
                     for i, (title, s, _) in enumerate(spans))


def metadata(c, pid, script_text, sheet, ch, ch_name, niche, rules, formula_hint):
    import captions
    board = json.loads(latest(c, pid, "storyboard")[0].read_text())
    words = json.loads(latest(c, pid, "words")[0].read_text())
    audio_s = float(latest(c, pid, "narration")[1]["duration_s"])
    times = scene_times(board["scenes"], words, audio_s)
    plan = build_plan(style_for(c, pid), board, words, audio_s)
    busy = [(x["start"], x["end"]) for k in ("text", "counters", "callouts") for x in plan[k]]
    pack = packaging.packages(c, pid, ch, script_text, "\n".join(x for x in (formula_hint, captions.style_hint(rules)) if x))
    accent = c.execute("SELECT strategy->'brand'->>'accent' FROM channels WHERE id=%s", (ch,)).fetchone()[0] or "#F59E0B"
    packaging.thumbnails(c, pid, pack, times, busy, accent)
    tags = ["#" + re.sub(r"[^A-Za-z0-9]", "", w) for w in (niche.split("-")[0], sheet["article"].split("(")[0], "learn") if w]
    kw_lines, tags = captions.apply(script_text, [], tags, rules)
    first = " ".join(split_sentences(script_text)[:2])
    tags = list(dict.fromkeys(tags))
    desc = "\n\n".join([first, "Chapters\n" + timestamps(chapter_spans(board, times)), credits(c, pid, sheet), *kw_lines, " ".join(tags)]).strip()
    meta = {"title": pack[0]["title"], "title_options": [p["title"] for p in pack], "packages": pack, "description": desc, "hashtags": tags, "format": LONG,
            "category": "Education", "made_for_kids": False, "synthetic_media_disclosure": False, "channel": ch_name}
    save_artifact(c, pid, "metadata", "metadata/youtube-v{v}.json", meta)
    set_status(c, pid, "staging", {"title": meta["title"]})
    return {"production_id": pid, "title": meta["title"]}


# ---------- Overview ----------

def scoreboard(c, limit=20):
    """Every published episode: its watch time, its Shorts, and how many viewers they sent. Latest reading of each."""
    latest = ("LEFT JOIN LATERAL (SELECT metrics FROM metrics_snapshots ms WHERE ms.publication_id=pu.id "
              "ORDER BY array_position(ARRAY['28d','7d','48h','24h'], ms.age_bucket) LIMIT 1) m ON true ")
    live = "pa.platform='youtube' AND pu.status='published'"
    rows = c.execute(
        "SELECT p.id, p.channel_id, coalesce(pu.detail->>'title', t.title), pu.url, pu.published_at, m.metrics FROM productions p "
        "JOIN topics t ON t.id=p.topic_id JOIN publications pu ON pu.production_id=p.id JOIN platform_accounts pa ON pa.id=pu.platform_account_id "
        + latest + f"WHERE p.format=%s AND p.source='auto' AND {live} ORDER BY pu.published_at DESC LIMIT %s", (LONG, limit)).fetchall()
    out = []
    for pid, ch, title, url, at, m in rows:
        m = m or {}
        made, clip_views = c.execute(
            "SELECT count(DISTINCT p.id), sum((m.metrics->>'views')::numeric) FROM productions p "
            f"LEFT JOIN (publications pu JOIN platform_accounts pa ON pa.id=pu.platform_account_id AND {live}) ON pu.production_id=p.id "
            + latest + "WHERE p.parent_id=%s AND p.status NOT IN ('rejected','failed')", (pid,)).fetchone()
        sent, minutes = m.get("from_shorts") or {}, m.get("estimatedMinutesWatched")
        test = c.execute("SELECT outcome, thumb_text FROM package_tests pt JOIN publications pu ON pu.id=pt.publication_id "
                         "WHERE pu.production_id=%s ORDER BY (outcome='won') DESC NULLS LAST, variant LIMIT 1", (pid,)).fetchone()
        sent_views, sent_min = sent.get("views", 0), sent.get("minutes", 0)
        own = (minutes or 0) - sent_min
        out.append({"id": pid, "channel_id": ch, "title": title, "url": url, "published_at": at, "views": m.get("views"),
                    "watch_minutes": minutes, "shorts": made, "shorts_views": int(clip_views) if clip_views is not None else None,
                    "from_shorts_views": sent.get("views"),
                    "click_through_pct": round(100 * sent_views / float(clip_views), 2) if sent and clip_views else None,
                    "watch_lift_pct": round(100 * sent_min / own, 1) if sent and own > 0 else None,
                    "thumbnail": test[1] if test and test[0] == "won" else None, "testing": bool(test and test[0] is None)})
    return out
