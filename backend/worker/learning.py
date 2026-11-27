"""Self-improvement from reviewer feedback (and later, real performance).

1. lessons(): recent feedback for a channel -> concrete instructions for the next scripts
   (tag guidance, most frequent first, plus the reviewer's latest notes verbatim).
2. choose(): Thompson-sampling bandit over templates / hook types. Reward today = approval;
   in Phase 7 the same arms get rewarded by views, watch time and revenue, so earners get scaled.
3. topic_penalty_sql(): topics similar to ones rejected as boring / off-niche sink in the queue.
No LLM here: pure bookkeeping and statistics.
"""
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
    """stats: {option: (wins, losses)}. Sample Beta(1+w, 1+l) per option, pick the max.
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


def arm_stats(conn, channel_id, column):
    """Approvals vs revise/reject per arm: this channel fully, other channels at half weight
    (template/hook lessons transfer; personas are channel-specific so they don't)."""
    assert column in ("template", "hook_type", "persona", "voice_speed")
    rows = conn.execute(
        f"SELECT channel_id = %s, {column}, count(*) FILTER (WHERE decision='approve'), count(*) FILTER (WHERE decision<>'approve') "
        f"FROM feedback WHERE {column} IS NOT NULL GROUP BY 1, 2", (channel_id,)).fetchall()
    key = (lambda v: float(v)) if column == "voice_speed" else (lambda v: v)
    own = {key(r[1]): (r[2], r[3]) for r in rows if r[0]}
    others = {key(r[1]): (r[2], r[3]) for r in rows if not r[0]}
    return own if column == "persona" else blend(own, others)


def channel_lessons(conn, channel_id):
    cfg = conn.execute("SELECT value FROM settings WHERE key='feedback'").fetchone()[0]
    rows = conn.execute("SELECT decision, reasons, notes FROM feedback WHERE channel_id=%s ORDER BY created_at DESC LIMIT %s",
                        (channel_id, cfg["lessons_window"])).fetchall()
    return lessons(rows, cfg["tags"], cfg["notes_in_prompt"])


# ---------- QA self-calibration ----------
BOUNDS = {"min_specificity": (2.0, 15.0), "max_hook_words": (10, 30), "max_words": (130, 220)}


def _clip(k, v):
    lo, hi = BOUNDS[k]
    return max(lo, min(hi, v))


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


def calibrate(conn, channel_id, reasons=()):
    """Tighten from a new review, relax from recent attempt failure rates; persist + log if changed."""
    from psycopg.types.json import Jsonb
    strat = conn.execute("SELECT strategy FROM channels WHERE id=%s", (channel_id,)).fetchone()[0]
    before = strat.get("qa")
    if not before:
        return None
    attempts = [a for (m,) in conn.execute(
        "SELECT a.meta->'attempts' FROM artifacts a JOIN productions p ON p.id=a.production_id "
        "WHERE p.channel_id=%s AND a.kind='script' ORDER BY a.created_at DESC LIMIT 10", (channel_id,)) for a in (m or [])]
    rates = {k: sum(1 for a in attempts if not a["checks"].get(k, True)) / len(attempts) for k in ("specific", "short_hook", "length")} if len(attempts) >= 5 else {}
    after = relax(tighten(before, reasons), rates)
    if after != before:
        conn.execute("UPDATE channels SET strategy = jsonb_set(strategy, '{qa}', %s) WHERE id=%s", (Jsonb(after), channel_id))
        conn.execute("INSERT INTO events (actor, entity, entity_id, action, detail) VALUES ('qa-calibrator','channel',%s,'qa_calibrated',%s)",
                     (channel_id, Jsonb({"before": before, "after": after, "reasons": list(reasons), "fail_rates": rates})))
    return after


# Topics like ones rejected for being boring or off-niche get score - penalty * similarity.
TOPIC_ORDER_SQL = (
    "t.score - %s * coalesce((SELECT max(similarity(t.normalized, rt.normalized)) FROM feedback f "
    "JOIN productions rp ON rp.id=f.production_id JOIN topics rt ON rt.id=rp.topic_id "
    "WHERE f.channel_id=t.channel_id AND f.reasons && ARRAY['boring_topic','wrong_niche']), 0)")
