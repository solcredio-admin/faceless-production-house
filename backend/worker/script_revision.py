"""Structured script step: hook, turn, problem, solution, close, with a fact-sheet line behind every claim.

Switched on by settings.content.script_revision; settings.content.script_llm names the settings.llm role
("writer" = local model, "claude"). The existing script QA still applies; the checks here are added to it.
The checks prove that citations exist and that numbers match the cited line. They cannot prove that a line
really supports a claim: the reviewer sees both side by side for that.
"""
import json, re

import llm
import style_registry
from production import NUM, clean_script, script_qa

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


def hook_limit(style, profile):
    """Words that fit in 3 seconds at the style's speaking rate."""
    return min(style["pacing"]["words_per_minute"] * 3 // 60, profile["max_hook_words"])


def messages(sheet, persona, style, profile, target_words, lessons=(), feedback=""):
    facts = "\n".join(f"[{i}] {f}" for i, f in enumerate(sheet["facts"], 1))
    system = "You write accurate, engaging narration for short educational videos."
    if persona:
        system += f" Your voice: {persona['style']}."
    prompt = (
        f"FACT SHEET about \"{sheet['topic']}\" (source: {sheet['source_url']}):\n{facts}\n\n"
        f"Write narration for a 60-second vertical video in the \"{style['name']}\" style ({style['pacing']['tempo']} tempo).\n"
        f"Length: the five parts together must be {profile['min_words']} to {profile['max_words']} words, aim for {target_words}.\n"
        "Reply with JSON holding these parts, in spoken order:\n"
        f"- hook: one sentence of at most {hook_limit(style, profile)} words, heard in the first 3 seconds\n"
        "- turn: reverse what the viewer now expects\n"
        "- problem: what stood in the way or went wrong\n"
        "- solution: how it was solved, answered or resolved, only as far as the fact sheet says\n"
        "- close: end with one clear closing line\n"
        "- claims: one entry for every factual statement in the five parts. \"claim\" is copied word for word from your "
        "narration, \"fact\" is the number of the fact-sheet line that supports it.\n"
        "Rules: use ONLY facts from the fact sheet. Never add a number, date or name that is not in it. "
        f"Include at least {profile['min_specificity']} concrete names or numbers per 100 words. "
        "Plain spoken English, no headings, labels, emojis or stage directions. "
        "Tell the story itself: never describe the video or what the viewer will learn. "
        "Never use em dashes or en dashes.")
    if lessons:
        prompt += "\nLessons from the reviewer (apply them):\n" + "\n".join(f"- {g}" for g in lessons)
    return [{"role": "system", "content": system}, {"role": "user", "content": prompt + feedback}]


def _flat(text):
    return " ".join(re.sub(r"[^\w\s]", "", text.lower()).split())


def _numbers(text):
    return {n.replace(",", "") for n in NUM.findall(text)}


def parse(reply, sheet, max_hook):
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
    return script, parts, claims, checks


HINTS = {
    "structure": "reply with the JSON object and fill all five parts",
    "hook_3s": "shorten the hook",
    "claims_cited": "give every claim a real fact line number",
    "claims_in_script": "copy each claim word for word from your narration",
    "claim_numbers_match": "cite the fact line that actually contains the claim's number",
    "numbers_claimed": "list a claim for every number you use",
    "length": "stay inside the word range",
    "no_meta_narration": "state the facts directly, never what the viewer will learn",
    "specific": "name more concrete facts from the fact sheet",
}


def generate(conn, sheet, persona, style_id, cfg, profile, target_words, *, role="writer", attempts=3,
             lessons=(), similarity=lambda text: 0, production_id=None):
    style = style_registry.load(style_id)
    limit = hook_limit(style, profile)
    feedback, log = "", []
    for attempt in range(attempts):
        reply, usage = llm.complete(conn, role, messages(sheet, persona, style, profile, target_words, lessons, feedback),
                                    max_tokens=1600, production_id=production_id, task="script_revision",
                                    temperature=persona.get("temperature") if persona else None, schema=SCHEMA)
        script, parts, claims, extra = parse(reply, sheet, limit)
        _, checks, stray = script_qa(script, sheet, cfg, similarity(script), profile)
        checks.update(extra)
        log.append({"attempt": attempt + 1, "checks": checks, "stray_numbers": stray, "words": len(script.split()),
                    "script": script, "parts": parts, "claims": claims, **usage})
        if all(checks.values()):
            return True, log
        failed = [k for k, v in checks.items() if not v]
        feedback = f"\n\nYour previous draft failed these checks: {'; '.join(HINTS.get(k, k) for k in failed)}."
        if stray:
            feedback += f" It used numbers not in the fact sheet: {', '.join(stray)}. Remove them."
        if "length" in failed:
            feedback += f" It had {len(script.split())} words."
    return False, log
