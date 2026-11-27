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


def arm_stats(conn, channel_id, column):
    """Approvals vs revise/reject per template or hook for one channel (column is a fixed identifier)."""
    assert column in ("template", "hook_type", "persona", "voice_speed")
    rows = conn.execute(
        f"SELECT {column}, count(*) FILTER (WHERE decision='approve'), count(*) FILTER (WHERE decision<>'approve') "
        f"FROM feedback WHERE channel_id=%s AND {column} IS NOT NULL GROUP BY 1", (channel_id,)).fetchall()
    return {(float(r[0]) if column == "voice_speed" else r[0]): (r[1], r[2]) for r in rows}


def channel_lessons(conn, channel_id):
    cfg = conn.execute("SELECT value FROM settings WHERE key='feedback'").fetchone()[0]
    rows = conn.execute("SELECT decision, reasons, notes FROM feedback WHERE channel_id=%s ORDER BY created_at DESC LIMIT %s",
                        (channel_id, cfg["lessons_window"])).fetchall()
    return lessons(rows, cfg["tags"], cfg["notes_in_prompt"])


# Topics like ones rejected for being boring or off-niche get score - penalty * similarity.
TOPIC_ORDER_SQL = (
    "t.score - %s * coalesce((SELECT max(similarity(t.normalized, rt.normalized)) FROM feedback f "
    "JOIN productions rp ON rp.id=f.production_id JOIN topics rt ON rt.id=rp.topic_id "
    "WHERE f.channel_id=t.channel_id AND f.reasons && ARRAY['boring_topic','wrong_niche']), 0)")
