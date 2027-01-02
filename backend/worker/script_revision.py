"""Structured script step: hook, turn, problem, solution, close, with a fact-sheet line behind every claim.

Switched on by settings.content.script_revision; settings.content.script_llm names the settings.llm role
("writer" = local model, "claude"). The existing script QA still applies; the checks here are added to it.
The checks prove that citations exist and that numbers match the cited line. They cannot prove that a line
really supports a claim: the reviewer sees both side by side for that.
"""
import json, re

import llm
import style_registry
from production import NUM, clean_script, script_qa, specificity

PARTS = ("hook", "turn", "problem", "solution", "close")
SCHEMA = {
    "type": "object", "additionalProperties": False, "required": [*PARTS, "claims"],
    "properties": {
        **{k: {"type": "string"} for k in PARTS},
        "claims": {"type": "array", "items": {
            "type": "object", "additionalProperties": False, "required": ["claim", "fact"],
            "properties": {"claim": {"type": "string"}, "fact": {"type": "integer"}}}},
    },
}


LOCAL_MAX_FACTS = 22  # keeps local 4B prompt safely inside llama.cpp's shared 8192-token context


def hook_limit(style, profile):
    """Words that fit in 3 seconds at the style's speaking rate."""
    return min(style["pacing"]["words_per_minute"] * 3 // 60, profile["max_hook_words"])


def select_facts(facts, max_facts=None, second_count=0):
    """Pick up to max_facts highest-signal lines while preserving original 1-based line numbers for citations."""
    indexed = list(enumerate(facts, 1))
    if not max_facts or len(indexed) <= max_facts:
        return indexed
    # Keep the first 5 lead sentences and up to 4 second-source lines, then fill with the richest concrete lines.
    lead = indexed[:5]
    tail_start = max(5, len(indexed) - second_count) if second_count else len(indexed)
    second = indexed[tail_start:][:4]
    kept_ids = {i for i, _ in lead + second}
    rest = [x for x in indexed if x[0] not in kept_ids]
    score = lambda item: (len(NUM.findall(item[1])) * 3 + sum(1 for w in item[1].split()[1:] if w[:1].isupper()), -item[0])
    chosen = sorted(rest, key=score, reverse=True)[: max(0, max_facts - len(kept_ids))]
    return sorted(lead + chosen + second, key=lambda x: x[0])


def messages(sheet, persona, style, profile, target_words, lessons=(), feedback="", *, max_facts=None, angle_hint="", audience=()):
    chosen = select_facts(sheet["facts"], max_facts=max_facts, second_count=int(sheet.get("second_count") or 0))
    facts = "\n".join(f"[{i}] {f}" for i, f in chosen)
    system = "You write gripping, accurate edutainment narration for short videos that both entertain and teach one clear concept."
    if persona:
        system += f" Your voice: {persona['style']}."
    prompt = (
        f"FACT SHEET about \"{sheet['topic']}\" (source: {sheet['source_url']}):\n{facts}\n\n"
        f"Write narration for a 60-second vertical video in the \"{style['name']}\" style ({style['pacing']['tempo']} tempo).\n"
        f"Length: the five parts together must be {profile['min_words']} to {profile['max_words']} words, aim for {target_words}.\n"
        "Dual-value edutainment rubric (every video MUST deliver BOTH):\n"
        "1) Entertainment craft: 3-second curiosity hook, a mid-video re-hook / pattern interrupt around 40-50% elapsed, clear tension-to-payoff arc, tight spoken rhythm with zero filler or meta narration.\n"
        "2) Educational depth: state and prove ONE concrete mental model, mechanism, or verifiable takeaway (never a random list of dates or trivia).\n"
        "Reply with JSON holding these parts, in spoken order:\n"
        f"- hook: one sentence of at most {hook_limit(style, profile)} words, heard in the first 3 seconds, opening a concrete curiosity gap or surprise\n"
        "- turn: mid-story pattern interrupt or twist (at least 8 words) that raises the stakes around 40-50% through the video\n"
        "- problem: what went wrong, stood in the way, or puzzled people\n"
        "- solution: explain the actual mechanism, mental model, or cause clearly (at least 18 words) so the viewer genuinely learns how or why it works, only from the fact sheet\n"
        "- close: one sharp closing takeaway (at least 6 words) that ties back to the hook\n"
        "- claims: one entry for every factual statement in the five parts. \"claim\" is copied word for word from your "
        "narration, \"fact\" is the bracketed number of the fact-sheet line that supports it.\n"
        "Rules: use ONLY facts from the fact sheet. Never add a number, date or name that is not in it. "
        f"Include at least {profile['min_specificity']} concrete names or numbers per 100 words. "
        "Plain spoken English (avoid clunky unit abbreviations when a plain word works), no headings, labels, emojis or stage directions. "
        "Tell the story itself: never describe the video or what the viewer will learn. "
        "Never use em dashes or en dashes.")
    if angle_hint:
        prompt += f"\nThis channel's point of view: {angle_hint}"
    if audience:
        prompt += "".join(f"\n{x}" for x in audience)
    if lessons:
        prompt += "\nLessons from the reviewer (apply them):\n" + "\n".join(f"- {g}" for g in lessons)
    return [{"role": "system", "content": system}, {"role": "user", "content": prompt + feedback}]


def _flat(text):
    return " ".join(re.sub(r"[^\w\s]", "", text.lower()).split())


def _numbers(text):
    return {n.replace(",", "") for n in NUM.findall(text)}


def parse(reply, sheet, max_hook, *, strict_rubric=False):
    """(script, parts, claims, checks). A reply that is not the asked JSON fails every check."""
    try:
        d = json.loads(re.search(r"\{.*\}", reply, re.S).group(0))
        parts = {k: clean_script(d[k]) for k in PARTS}
        raw = [(clean_script(c["claim"]), int(c["fact"])) for c in d["claims"]]
    except (AttributeError, KeyError, TypeError, ValueError):
        return "", {}, [], {"structure": False}
    script = " ".join(parts[k] for k in PARTS if parts[k])
    claims = [{"claim": t, "fact": n, "line": sheet["facts"][n - 1] if 1 <= n <= len(sheet["facts"]) else None}
              for t, n in raw]
    quoted = [_flat(c["claim"]) for c in claims if _flat(c["claim"])]
    numbered = [s for s in re.split(r"(?<=[.!?])\s+", script) if NUM.search(s)]
    checks = {
        "structure": all(parts.values()),
        "hook_3s": 0 < len(parts["hook"].split()) <= max_hook,
        "claims_cited": bool(claims) and all(c["line"] for c in claims),
        "claims_in_script": all(q in _flat(script) for q in quoted),
        # a number must be in the line cited for it, not merely somewhere on the sheet
        "claim_numbers_match": all(_numbers(c["claim"]) <= _numbers(c["line"] or "") for c in claims),
        "numbers_claimed": all(any(n in _numbers(c["claim"]) for c in claims) for s in numbered for n in _numbers(s)),
    }
    if strict_rubric:
        checks["mid_rehook"] = len(parts["turn"].split()) >= 6
        checks["clear_takeaway"] = len(parts["solution"].split()) >= 12 and len(parts["close"].split()) >= 5
    return script, parts, claims, checks


HINTS = {
    "structure": "reply with the JSON object and fill all five parts",
    "hook_3s": "shorten the hook",
    "mid_rehook": "make the turn a punchy mid-video re-hook of at least 6 words",
    "clear_takeaway": "make solution explain the clear mechanism (at least 12 words) and close deliver a sharp takeaway (at least 5 words)",
    "claims_cited": "give every claim a real fact line number",
    "claims_in_script": "copy each claim word for word from your narration",
    "claim_numbers_match": "cite the fact line that actually contains the claim's number",
    "numbers_claimed": "list a claim for every number you use",
    "not_explicit": "remove all sexual, graphic or self-harm wording",
    "length": "stay inside the word range",
    "no_meta_narration": "state the facts directly, never what the viewer will learn",
    "specific": "name more concrete facts from the fact sheet",
}


def effective_role(conn, cfg):
    """Route script generation by quality ROI while enforcing a strict daily Claude call cap tracked in ai_usage."""
    role = cfg.get("script_llm", "writer")
    cap = cfg.get("script_claude_daily_cap")
    if role == "claude" and cap is not None:
        used = conn.execute(
            "SELECT count(*) FROM ai_usage WHERE task IN ('script_revision','long_script') AND provider IN ('anthropic','claude') AND at > now() - interval '24 hours'"
        ).fetchone()[0]
        if int(used or 0) >= int(cap):
            return "writer"
    return role


def generate(conn, sheet, persona, style_id, cfg, profile, target_words, *, role="writer", attempts=3,
             lessons=(), similarity=lambda text: 0, production_id=None, angle_hint="", audience=()):
    style = style_registry.load(style_id)
    limit = hook_limit(style, profile)
    if role == "claude" and cfg.get("script_claude_daily_cap") is not None:
        role = effective_role(conn, cfg)
    max_facts = LOCAL_MAX_FACTS if role == "writer" else None
    feedback, log = "", []
    for attempt in range(attempts):
        reply, usage = llm.complete(
            conn, role,
            messages(sheet, persona, style, profile, target_words, lessons, feedback,
                     max_facts=max_facts, angle_hint=angle_hint, audience=audience),
            max_tokens=1400 if role == "writer" else 1600, production_id=production_id, task="script_revision",
            temperature=persona.get("temperature") if persona else None, schema=SCHEMA)
        script, parts, claims, extra = parse(reply, sheet, limit, strict_rubric=True)
        _, checks, stray = script_qa(script, sheet, cfg, similarity(script), profile)
        checks.update(extra)
        log.append({"attempt": attempt + 1, "checks": checks, "stray_numbers": stray, "words": len(script.split()),
                    "specificity": specificity(script), "script": script, "parts": parts, "claims": claims, **usage})
        if all(checks.values()):
            return True, log
        failed = [k for k, v in checks.items() if not v]
        feedback = f"\n\nYour previous draft failed these checks: {'; '.join(HINTS.get(k, k) for k in failed)}."
        if stray:
            feedback += f" It used numbers not in the fact sheet: {', '.join(stray)}. Remove them."
        if "length" in failed:
            feedback += f" It had {len(script.split())} words."
    return False, log
