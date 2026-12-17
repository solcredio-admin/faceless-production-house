"""Versioned Trending Formula Registry & bandit/prompt helpers (Phase 9).

A Trending Formula is a structured bundle:
  {topic_archetype, hook_pattern, narrative_arc, pacing_target, visual_style, title_pattern, audio_mood}
Formulas compete as complete arms (`formula_id`) in `learning.py` Thompson-sampling bandit and
transfer winning patterns across channels at fractional weight.
"""
import re
from psycopg.types.json import Jsonb

VALID_STATUSES = ("draft", "active", "paused", "retired")
VALID_MOODS = ("curious", "tense", "warm", "upbeat")
FORMULA_ID_RE = re.compile(r"^[a-z0-9][a-z0-9-]{2,60}$")

HOOK_FALLBACK = {
    "curiosity_gap": "question",
    "myth_bust": "myth_vs_reality",
    "scale_shock": "surprising_fact",
    "counterintuitive": "surprising_fact",
    "counterintuitive_consequence": "surprising_fact",
    "what_if": "question",
    "timeline_hook": "imagine",
}

ARC_FALLBACK = {
    "tension_turn_reveal": "explainer",
    "myth_bust_proof": "explainer",
    "scale_escalation": "how_it_works",
    "step_by_step_mechanism": "how_it_works",
    "cause_twist_consequence": "what_if",
    "timeline_reveal": "story",
}

FORMULA_COLS = (
    "id, version, name, status, origin, topic_archetype, hook_pattern, narrative_arc, "
    "pacing_target, visual_style, title_pattern, audio_mood, spec, created_at, updated_at"
)


def _row_to_dict(row):
    if not row:
        return None
    d = dict(zip([c.strip() for c in FORMULA_COLS.split(",")], row))
    for k in ("created_at", "updated_at"):
        if d.get(k) is not None and hasattr(d[k], "isoformat"):
            d[k] = d[k].isoformat()
    return d


def active_formulas(conn):
    rows = conn.execute(f"SELECT {FORMULA_COLS} FROM formulas WHERE status='active' ORDER BY id").fetchall()
    return [_row_to_dict(r) for r in rows]


def all_formulas(conn):
    rows = conn.execute(
        f"SELECT {FORMULA_COLS} FROM formulas ORDER BY (status='active') DESC, updated_at DESC, id"
    ).fetchall()
    return [_row_to_dict(r) for r in rows]


def get_formula(conn, formula_id):
    if not formula_id:
        return None
    row = conn.execute(f"SELECT {FORMULA_COLS} FROM formulas WHERE id=%s", (formula_id,)).fetchone()
    return _row_to_dict(row)


def resolve_bundle(formula, cfg, strat, available_styles=()):
    """Map a formula bundle onto valid channel production arms (template, hook_type, style, audio_mood). Pure."""
    templates = list(cfg.get("templates") or ["explainer"])
    hooks = list(cfg.get("hooks") or ["question"])

    arc = (formula.get("narrative_arc") or "").strip()
    template = arc if arc in templates else ARC_FALLBACK.get(arc)
    if template not in templates:
        template = templates[0]

    hp = (formula.get("hook_pattern") or "").strip()
    hook_type = hp if hp in hooks else HOOK_FALLBACK.get(hp)
    if hook_type not in hooks:
        hook_type = hooks[0]

    style = strat.get("style")
    f_style = formula.get("visual_style")
    if cfg.get("style_arms") and not strat.get("lock_style") and f_style:
        allowed = list(strat.get("styles") or available_styles or [])
        if not allowed or f_style in allowed:
            style = f_style

    mood = formula.get("audio_mood") or "curious"
    if mood not in VALID_MOODS:
        mood = "curious"
    return {"template": template, "hook_type": hook_type, "style": style, "audio_mood": mood}


def formula_prompt_block(formula):
    """Turn a formula bundle into concise script-writing guidance lines. Pure, unit-tested."""
    if not formula:
        return []
    spec = formula.get("spec") or {}
    pacing = formula.get("pacing_target") or {}
    lines = [f"Trending formula: {formula.get('name', formula.get('id'))} (v{formula.get('version', 1)})."]
    if spec.get("hook_guidance"):
        lines.append(f"Hook pattern ({formula.get('hook_pattern')}): {spec['hook_guidance']}")
    if spec.get("arc_guidance"):
        lines.append(f"Narrative arc ({formula.get('narrative_arc')}): {spec['arc_guidance']}")
    rehook = pacing.get("rehook_pct")
    if rehook:
        lines.append(f"Pacing: include a curiosity re-hook or turn around {rehook}% through the script.")
    if spec.get("visual_format"):
        lines.append(f"Visual framing: write concrete, visual beats suited for a {spec['visual_format'].replace('_', ' ')}.")
    return lines


def title_prompt_hint(formula):
    """Single-line title packaging instruction derived from the formula. Pure."""
    if not formula:
        return ""
    spec = formula.get("spec") or {}
    pat = (formula.get("title_pattern") or "").replace("_", " ").strip()
    guide = (spec.get("title_guidance") or "").strip()
    if guide:
        return f"Title packaging ({pat}): {guide}"
    if pat:
        return f"Use a {pat} title pattern."
    return ""


def upsert_formula(conn, data):
    """Create or version-bump a formula in the registry."""
    fid = data["id"].strip().lower()
    if not FORMULA_ID_RE.match(fid):
        raise ValueError("formula id must be 3-61 lowercase letters, digits, or hyphens")
    status = data.get("status", "active")
    if status not in VALID_STATUSES:
        raise ValueError(f"invalid status: {status}")
    mood = data.get("audio_mood", "curious")
    if mood not in VALID_MOODS:
        mood = "curious"
    row = conn.execute(
        "INSERT INTO formulas (id, version, name, status, origin, topic_archetype, hook_pattern, narrative_arc, "
        "pacing_target, visual_style, title_pattern, audio_mood, spec) "
        "VALUES (%s, 1, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) "
        "ON CONFLICT (id) DO UPDATE SET "
        "version = formulas.version + 1, name = EXCLUDED.name, status = EXCLUDED.status, "
        "topic_archetype = EXCLUDED.topic_archetype, hook_pattern = EXCLUDED.hook_pattern, "
        "narrative_arc = EXCLUDED.narrative_arc, pacing_target = EXCLUDED.pacing_target, "
        "visual_style = EXCLUDED.visual_style, title_pattern = EXCLUDED.title_pattern, "
        "audio_mood = EXCLUDED.audio_mood, spec = EXCLUDED.spec, updated_at = now() "
        f"RETURNING {FORMULA_COLS}",
        (
            fid,
            data["name"].strip(),
            status,
            data.get("origin", "manual"),
            data.get("topic_archetype", "breaking_discovery").strip(),
            data.get("hook_pattern", "question").strip(),
            data.get("narrative_arc", "explainer").strip(),
            Jsonb(data.get("pacing_target") or {}),
            data.get("visual_style") or None,
            data.get("title_pattern", "mystery_object").strip(),
            mood,
            Jsonb(data.get("spec") or {}),
        ),
    ).fetchone()
    return _row_to_dict(row)


def formula_scoreboard(conn, channel_id=None):
    """Aggregate live performance & bandit win rates for every formula."""
    items = all_formulas(conn)
    by_id = {f["id"]: f for f in items}
    for f in items:
        f["stats"] = {
            "productions": 0,
            "published": 0,
            "wins": 0.0,
            "losses": 0.0,
            "win_rate": None,
            "avg_hook_retention": None,
            "avg_view_pct": None,
            "avg_views_percentile": None,
            "measured_7d": 0,
        }

    ch_filter = "AND p.channel_id = %s" if channel_id else ""
    params = (channel_id,) if channel_id else ()

    # Production counts
    for fid, total, pub in conn.execute(
        f"SELECT p.formula_id, count(*), count(*) FILTER (WHERE p.status='published') "
        f"FROM productions p WHERE p.formula_id IS NOT NULL {ch_filter} GROUP BY p.formula_id",
        params,
    ).fetchall():
        if fid in by_id:
            by_id[fid]["stats"]["productions"] = int(total)
            by_id[fid]["stats"]["published"] = int(pub)

    # Human feedback wins/losses
    fb_filter = "AND channel_id = %s" if channel_id else ""
    for fid, w, l in conn.execute(
        f"SELECT formula_id, count(*) FILTER (WHERE decision='approve'), count(*) FILTER (WHERE decision<>'approve') "
        f"FROM feedback WHERE formula_id IS NOT NULL AND template IS DISTINCT FROM 'curated' {fb_filter} GROUP BY formula_id",
        params,
    ).fetchall():
        if fid in by_id:
            by_id[fid]["stats"]["wins"] += float(w)
            by_id[fid]["stats"]["losses"] += float(l)

    # Bot review wins/losses (0.25 weight, matching learning.arm_stats)
    for fid, w, l in conn.execute(
        f"SELECT p.formula_id, "
        "sum(CASE WHEN br.decision='approve' THEN 0.25 ELSE 0 END), "
        "sum(CASE WHEN br.decision='reject' THEN 0.25 ELSE 0 END) "
        "FROM bot_reviews br JOIN productions p ON p.id=br.production_id "
        "JOIN LATERAL (SELECT sha256 FROM artifacts WHERE production_id=p.id AND kind='render' ORDER BY version DESC LIMIT 1) cr "
        "ON cr.sha256=br.render_sha256 "
        f"WHERE br.decision IN ('approve','reject') AND br.confidence >= 0.98 "
        "AND br.notes NOT LIKE 'Auto-rejected because the strict publish bar was not met.%%' "
        f"AND p.formula_id IS NOT NULL {ch_filter} GROUP BY p.formula_id",
        params,
    ).fetchall():
        if fid in by_id:
            by_id[fid]["stats"]["wins"] += float(w or 0)
            by_id[fid]["stats"]["losses"] += float(l or 0)

    # 7-day YouTube audience metrics & fractional bandit reward
    for fid, n, hook_ret, view_pct, score_avg, sw, sl in conn.execute(
        f"SELECT p.formula_id, count(*), "
        "avg((ms.metrics->>'hook_retention')::float), "
        "avg((ms.metrics->>'avg_view_pct')::float), "
        "avg(ms.score::float), "
        "sum(ms.score) / 100.0, sum(100 - ms.score) / 100.0 "
        "FROM metrics_snapshots ms JOIN publications pu ON pu.id=ms.publication_id "
        "JOIN productions p ON p.id=pu.production_id "
        f"WHERE ms.age_bucket='7d' AND ms.score IS NOT NULL AND p.formula_id IS NOT NULL {ch_filter} "
        "GROUP BY p.formula_id",
        params,
    ).fetchall():
        if fid in by_id:
            st = by_id[fid]["stats"]
            st["measured_7d"] = int(n)
            st["avg_hook_retention"] = round(hook_ret, 1) if hook_ret is not None else None
            st["avg_view_pct"] = round(view_pct, 1) if view_pct is not None else None
            st["avg_views_percentile"] = round(score_avg, 1) if score_avg is not None else None
            st["wins"] += float(sw or 0)
            st["losses"] += float(sl or 0)

    for f in items:
        st = f["stats"]
        st["wins"] = round(st["wins"], 2)
        st["losses"] = round(st["losses"], 2)
        tot = st["wins"] + st["losses"]
        st["win_rate"] = round((st["wins"] / tot) * 100, 1) if tot > 0 else None

    return items
