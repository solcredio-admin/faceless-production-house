"""Per-niche caption rules: how many search keyword phrases, hashtags on or off, and sample captions to write like. Pure.

Stored in channels.strategy.caption_rules. No rules means nothing changes (keywords 0, hashtags on, no samples)."""
import re
from collections import Counter

STOP = set("""about above after again all also and any are because been before being below between both but can could did does doing
down during each few for from further had has have having her here hers him his how into its just like more most not now off once
only other our out over own same she should some such than that the their theirs them then there these they this those through too
under until very was were what when where which while who whom why will with would you your yours really actually going gonna
thing things got get""".split())
DEFAULTS = {"keywords": 0, "hashtags": True, "samples": []}


def rules(strategy):
    return {**DEFAULTS, **((strategy or {}).get("caption_rules") or {})}


def check(r):
    """A rules dict from the dashboard, cleaned or refused. Raises ValueError."""
    kw, tags, samples = r.get("keywords", 0), r.get("hashtags", True), r.get("samples", [])
    if not isinstance(kw, int) or isinstance(kw, bool) or not 0 <= kw <= 15:
        raise ValueError("keywords must be a whole number from 0 to 15")
    if not isinstance(tags, bool):
        raise ValueError("hashtags must be on or off")
    if not isinstance(samples, list) or len(samples) > 10 or any(not isinstance(s, str) for s in samples):
        raise ValueError("up to 10 sample captions")
    return {"keywords": kw, "hashtags": tags, "samples": [" ".join(s.split())[:120] for s in samples if s.strip()]}


def keyword_phrases(text, n):
    """The n most repeated two-word phrases (then single words) that are not filler, as people would search them. Pure."""
    words = [w for w in re.findall(r"[a-z][a-z'-]{2,}", text.lower())]
    keep = [w if w not in STOP else None for w in words]
    pairs = Counter(f"{a} {b}" for a, b in zip(keep, keep[1:]) if a and b)
    singles = Counter(w for w in keep if w and len(w) > 3)
    out = [p for p, k in pairs.most_common() if k > 1][:n]
    for w, _ in singles.most_common():
        if len(out) >= n:
            break
        if not any(w in p.split() for p in out):
            out.append(w)
    return out[:n]


def apply(text, lines, tags, r):
    """Description lines and hashtags after the niche's rules."""
    if r["keywords"]:
        found = keyword_phrases(text, r["keywords"])
        if found:
            lines = [*lines, "Keywords: " + ", ".join(found)]
    return lines, (tags if r["hashtags"] else [])


def style_hint(r):
    """Sentence for a title prompt, or empty."""
    return ("\n\nWrite in the style of these earlier titles:\n" + "\n".join(f"- {s}" for s in r["samples"][:5])) if r["samples"] else ""
