"""Self-improvement from owner feedback, bot decisions, and published performance.

1. lessons(): recent feedback for a channel -> concrete instructions for the next scripts
   (tag guidance, most frequent first, plus the reviewer's latest notes verbatim).
2. choose(): Thompson-sampling bandit over templates / hook types. Reward today = approval;
   confident bot decisions count lightly; 7-day audience scores add a performance reward.
3. topic_penalty_sql(): topics similar to ones rejected as boring / off-niche sink in the queue.
No LLM here: pure bookkeeping and statistics.
"""
import re
import random
from collections import Counter


def lessons(rows, tag_cfg, notes_in_prompt=5):
    """rows: [(decision, reasons[], notes)] newest first. Returns instruction strings. Pure, unit-tested."""
    counts = Counter(t for d, reasons, _ in rows if d != "approve" for t in reasons)
    out = [tag_cfg[t]["guidance"] for t, _ in counts.most_common() if tag_cfg.get(t, {}).get("guidance")]
    keep = Counter(t for d, reasons, _ in rows if d == "approve" for t in reasons if tag_cfg.get(t, {}).get("positive"))
    out += [tag_cfg[t]["guidance"] for t, _ in keep.most_common() if tag_cfg[t].get("guidance")]
    notes = [n.strip() for d, _, n in rows if n and n.strip() and d != "approve"][:notes_in_prompt]
    out += [f'Reviewer said: "{n}"' for n in notes]
    liked = [n.strip() for d, _, n in rows if n and n.strip() and d == "approve"][:2]
    out += [f'Reviewer liked: "{n}" (keep doing this)' for n in liked]
    return out


def choose(options, stats, rng=random):
    """stats: weighted {option: (wins, losses)}. Sample Beta(1+w, 1+l) per option, pick the max.
    Untried options get Beta(1,1), so they still get tested. Pure, unit-tested."""
    best, best_draw = None, -1.0
    for o in options:
        w, l = stats.get(o, (0, 0))
        draw = rng.betavariate(1 + w, 1 + l)
        if draw > best_draw:
            best, best_draw = o, draw
    return best


def blend(own, others, weight=0.5):
    """Channel's own results count fully; other channels' results count at `weight`. Pure, unit-tested."""
    keys = set(own) | set(others)
    return {k: (own.get(k, (0, 0))[0] + weight * others.get(k, (0, 0))[0],
                own.get(k, (0, 0))[1] + weight * others.get(k, (0, 0))[1]) for k in keys}


def summarize_arms(stats, options):
    """Honest summary for people: 'leading' needs real wins, 'avoiding' is what keeps losing, the rest is untested.
    (The old 'best' picked the max posterior among *seen* arms, which early on was a rejected one.) Pure, unit-tested."""
    rnd = lambda x: round(float(x), 1)
    winners = {k: v for k, v in stats.items() if v[0] > 0}
    lead = max(winners.items(), key=lambda kv: (kv[1][0] + 1) / (kv[1][0] + kv[1][1] + 2)) if winners else None
    losers = {k: v for k, v in stats.items() if v[1] > v[0] and (not lead or k != lead[0])}
    avoid = max(losers.items(), key=lambda kv: kv[1][1] - kv[1][0]) if losers else None
    return {"leading": {"arm": lead[0], "wins": rnd(lead[1][0]), "losses": rnd(lead[1][1])} if lead else None,
            "avoiding": {"arm": avoid[0], "wins": rnd(avoid[1][0]), "losses": rnd(avoid[1][1])} if avoid else None,
            "untested": [o for o in options if o not in stats]}


def arm_stats(conn, channel_id, column):
    """Human decisions count fully, bot decisions at 0.25 weight, audience scores fractionally.
    Other channels transfer at half weight except for channel-specific personas."""
    assert column in ("template", "hook_type", "persona", "voice_speed", "style", "formula_id")
    rows = conn.execute(
        f"SELECT channel_id = %s, {column}, count(*) FILTER (WHERE decision='approve'), count(*) FILTER (WHERE decision<>'approve') "
        f"FROM feedback WHERE {column} IS NOT NULL AND template IS DISTINCT FROM 'curated' GROUP BY 1, 2", (channel_id,)).fetchall()
    key = (lambda v: float(v)) if column == "voice_speed" else (lambda v: v)
    own = {key(r[1]): (r[2], r[3]) for r in rows if r[0]}
    others = {key(r[1]): (r[2], r[3]) for r in rows if not r[0]}
    bot = conn.execute(
        f"SELECT p.channel_id = %s, p.{column}, "
        "sum(CASE WHEN br.decision='approve' THEN 0.25 ELSE 0 END), "
        "sum(CASE WHEN br.decision='reject' THEN 0.25 ELSE 0 END) "
        "FROM bot_reviews br JOIN productions p ON p.id=br.production_id "
        "JOIN LATERAL (SELECT sha256 FROM artifacts WHERE production_id=p.id AND kind='render' "
        "ORDER BY version DESC LIMIT 1) current_render ON current_render.sha256=br.render_sha256 "
        f"WHERE br.decision IN ('approve','reject') AND br.confidence >= 0.98 "
        "AND br.notes NOT LIKE 'Auto-rejected because the strict publish bar was not met.%%' "
        f"AND p.{column} IS NOT NULL GROUP BY 1, 2", (channel_id,)).fetchall()
    own = add(own, {key(r[1]): (float(r[2]), float(r[3])) for r in bot if r[0]})
    others = add(others, {key(r[1]): (float(r[2]), float(r[3])) for r in bot if not r[0]})
    # Audience reward (Phase 7): each published video's 7-day percentile score s adds s/100 wins and 1-s/100 losses.
    perf = conn.execute(
        f"SELECT p.channel_id = %s, p.{column}, sum(ms.score) / 100.0, sum(100 - ms.score) / 100.0 FROM metrics_snapshots ms "
        f"JOIN publications pu ON pu.id=ms.publication_id JOIN productions p ON p.id=pu.production_id "
        f"WHERE ms.age_bucket='7d' AND ms.score IS NOT NULL AND p.{column} IS NOT NULL GROUP BY 1, 2", (channel_id,)).fetchall()
    own = add(own, {key(r[1]): (float(r[2]), float(r[3])) for r in perf if r[0]})
    others = add(others, {key(r[1]): (float(r[2]), float(r[3])) for r in perf if not r[0]})
    return own if column == "persona" else blend(own, others)


def add(a, b):
    """Sum two {arm: (wins, losses)} maps. Pure."""
    return {k: (a.get(k, (0, 0))[0] + b.get(k, (0, 0))[0], a.get(k, (0, 0))[1] + b.get(k, (0, 0))[1]) for k in set(a) | set(b)}


def from_audience(profile, top, bottom):
    """Move QA toward what the best-performing third had in common. top/bottom: lists of
    {"specificity", "words", "hook_words"} for the top and bottom thirds by 7-day score. Pure, unit-tested."""
    if len(top) < 2 or len(bottom) < 2:
        return dict(profile)
    mean = lambda xs, k: sum(x[k] for x in xs) / len(xs)
    p = dict(profile)
    ts, bs = mean(top, "specificity"), mean(bottom, "specificity")
    if ts - bs >= 1.0:
        p["min_specificity"] = _clip("min_specificity", round(p["min_specificity"] + 0.25 * (ts - p["min_specificity"]), 1))
    if mean(bottom, "words") - mean(top, "words") >= 10:
        p["max_words"] = _clip("max_words", max(p["max_words"] - 5, p["min_words"] + 20))
    if mean(bottom, "hook_words") - mean(top, "hook_words") >= 2:
        p["max_hook_words"] = _clip("max_hook_words", p["max_hook_words"] - 1)
    return p


def channel_lessons(conn, channel_id):
    cfg = conn.execute("SELECT value FROM settings WHERE key='feedback'").fetchone()[0]
    rows = conn.execute("SELECT decision, reasons, notes FROM feedback WHERE channel_id=%s AND template IS DISTINCT FROM 'curated' ORDER BY created_at DESC LIMIT %s",
                        (channel_id, cfg["lessons_window"])).fetchall()
    return lessons(rows, cfg["tags"], cfg["notes_in_prompt"])


def audience_lines(rows):
    """rows: [(opening sentence, share still watching early on)]. Prompt lines naming what held viewers. Pure."""
    if len(rows) < 4:
        return []
    ranked = sorted(rows, key=lambda r: -r[1])
    quote = lambda xs: "; ".join(f'"{t}"' for t, _ in xs)
    return [f"Openings that kept viewers watching: {quote(ranked[:2])}.", f"Openings that lost viewers: {quote(ranked[-2:])}."]


def retention_lessons(conn, channel_id):
    """What the channel's own retention curves say about openings."""
    rows = conn.execute(
        "SELECT a.meta->>'text', (ms.metrics->>'hook_retention')::float FROM metrics_snapshots ms "
        "JOIN publications pu ON pu.id=ms.publication_id JOIN productions p ON p.id=pu.production_id "
        "JOIN LATERAL (SELECT meta FROM artifacts WHERE production_id=p.id AND kind='script' ORDER BY version DESC LIMIT 1) a ON true "
        "WHERE p.channel_id=%s AND p.format='short-9x16' AND ms.age_bucket='7d' AND ms.metrics->>'hook_retention' IS NOT NULL", (channel_id,)).fetchall()
    return audience_lines([(re.split(r"(?<=[.!?])\s", t, maxsplit=1)[0], r) for t, r in rows if t])


# ---------- QA self-calibration ----------
BOUNDS = {"min_specificity": (2.0, 15.0), "max_hook_words": (7, 12), "max_words": (130, 220)}
DEFAULT_QA = {"min_words": 120, "max_words": 190, "max_hook_words": 12, "min_specificity": 6.0}


def _clip(k, v):
    lo, hi = BOUNDS[k]
    return max(lo, min(hi, v))


NOT_A_SHORT = ("episode", "clip")   # templates whose feedback says nothing about the rules for written Shorts


def tighten(profile, reasons):
    """A reviewer rejected something QA passed: make the matching check stricter. Pure, unit-tested."""
    p = dict(profile)
    if "too_generic" in reasons:
        p["min_specificity"] = _clip("min_specificity", p["min_specificity"] + 0.5)
    if "weak_hook" in reasons:
        p["max_hook_words"] = _clip("max_hook_words", p["max_hook_words"] - 1)
    if "too_long" in reasons:
        p["max_words"] = _clip("max_words", max(p["max_words"] - 5, p["min_words"] + 20))
    return p


def relax(profile, fail_rates, threshold=0.6):
    """A check that fails most recent script attempts loosens a little so production doesn't stall. Pure, unit-tested."""
    p = dict(profile)
    if fail_rates.get("specific", 0) > threshold:
        p["min_specificity"] = _clip("min_specificity", p["min_specificity"] - 0.5)
    if fail_rates.get("short_hook", 0) > threshold:
        p["max_hook_words"] = _clip("max_hook_words", p["max_hook_words"] + 1)
    if fail_rates.get("length", 0) > threshold:
        p["max_words"] = _clip("max_words", p["max_words"] + 5)
    return p


def calibrate(conn, channel_id, reasons=(), relax_on_failures=True):
    """Tighten from review reasons; only human reviews may loosen repeated draft-failure checks."""
    from psycopg.types.json import Jsonb
    strat = conn.execute("SELECT strategy FROM channels WHERE id=%s", (channel_id,)).fetchone()[0]
    before = strat.get("qa") or dict(DEFAULT_QA)
    attempts = [a for (m,) in conn.execute(
        "SELECT a.meta->'attempts' FROM artifacts a JOIN productions p ON p.id=a.production_id "
        "WHERE p.channel_id=%s AND p.format='short-9x16' AND p.parent_id IS NULL AND a.kind='script' ORDER BY a.created_at DESC LIMIT 10", (channel_id,)) for a in (m or [])]
    rates = {k: sum(1 for a in attempts if not a["checks"].get(k, True)) / len(attempts) for k in ("specific", "short_hook", "length")} if len(attempts) >= 5 else {}
    after = tighten(before, reasons)
    if relax_on_failures:
        after = relax(after, rates)
    if after != strat.get("qa"):
        conn.execute("UPDATE channels SET strategy = jsonb_set(strategy, '{qa}', %s) WHERE id=%s", (Jsonb(after), channel_id))
        conn.execute("INSERT INTO events (actor, entity, entity_id, action, detail) VALUES ('qa-calibrator','channel',%s,'qa_calibrated',%s)",
                     (channel_id, Jsonb({"before": before, "after": after, "reasons": list(reasons), "fail_rates": rates,
                                         "source": "human-review" if relax_on_failures else "quality-bot"})))
    return after


# Topics like ones rejected for being boring or off-niche sink (- penalty * similarity),
# while topics similar to proven winners (7d audience score >= 75 or positively approved) rise (+15 * similarity).
TOPIC_ORDER_SQL = (
    "t.score - %s * coalesce((SELECT max(similarity(t.normalized, rt.normalized)) FROM feedback f "
    "JOIN productions rp ON rp.id=f.production_id JOIN topics rt ON rt.id=rp.topic_id "
    "WHERE f.channel_id=t.channel_id AND f.reasons && ARRAY['boring_topic','wrong_niche']), 0) "
    "+ 15.0 * coalesce((SELECT max(similarity(t.normalized, wt.normalized)) FROM productions wp "
    "JOIN topics wt ON wt.id=wp.topic_id "
    "LEFT JOIN publications wpu ON wpu.production_id=wp.id "
    "LEFT JOIN metrics_snapshots wms ON wms.publication_id=wpu.id AND wms.age_bucket='7d' "
    "WHERE wp.channel_id=t.channel_id AND (wms.score >= 75 OR EXISTS ("
    "SELECT 1 FROM feedback wf WHERE wf.production_id=wp.id AND wf.decision='approve'))), 0)")
