"""Topic QA stage: deterministic checks on scored topics (brief section 5). No LLM, no network.

Pulls up to `batch` topics with qa IS NULL. Pass -> stays 'candidate' (ready for human approval).
Fail -> 'research' (needs more material) or 'rejected' (sensitive / not advertiser friendly), with reasons.
Claim extraction and cross-source fact checking need the local LLM and join in Phase 4.
"""
import os
import re

import psycopg
from psycopg.types.json import Jsonb

from production import explicit


def check(title, breakdown, n_sources, rules):
    """Pure function: returns (passed, status, reasons, checks). Unit-tested."""
    comps = breakdown.get("components", {})
    t = title.lower()
    words = set(re.findall(r"[a-z\-]+", t))
    # Short terms must match a whole word ("sex" must not hit "sextant"); long ones may prefix-match ("terror" -> "terrorist").
    hit = lambda terms: [w for w in terms if any(x == w or (len(w) >= 6 and x.startswith(w)) for x in words)]
    checks = {
        "clear_audience": comps.get("demand", {}).get("score", 0) >= rules["min_demand_score"],
        "enough_material": (
            n_sources >= 2
            or (breakdown.get("source") in ("wikipedia", "youtube") and _bytes(comps) >= rules["min_article_bytes"])
            or (breakdown.get("source") == "rss" and bool(breakdown.get("direct_news")) and len(breakdown.get("news_summary") or "") >= 80)
            or (breakdown.get("source") == "trend_radar" and (len(breakdown.get("trusted_sources") or []) >= 2 or len(breakdown.get("trend_summary") or "") >= 80))
        ),
        "not_sensitive": not hit(rules["sensitive"]),
        "advertiser_friendly": not hit(rules["not_advertiser_friendly"]) and not explicit(title),
        "not_duplicate": comps.get("originality", {}).get("score", 100) >= 40,
        "explainable": not re.match(r"^(list|lists|index|outline|timeline|glossary) of\b", t),  # list articles have no prose to script from
    }
    reasons = [k for k, ok in checks.items() if not ok]
    if not checks["not_sensitive"] or not checks["advertiser_friendly"]:
        return False, "rejected", reasons, checks
    if reasons:
        return False, "research", reasons, checks
    return True, "candidate", [], checks


def _bytes(comps):
    m = re.search(r"([\d,]+) bytes", comps.get("reliability", {}).get("evidence", ""))
    return int(m.group(1).replace(",", "")) if m else 0


def run(payload):
    batch = int(payload.get("batch", 200))
    out = {"checked": 0, "passed": 0, "research": 0, "rejected": 0}
    with psycopg.connect(os.environ["DATABASE_URL"]) as c:
        rules = c.execute("SELECT value FROM settings WHERE key='topic_qa'").fetchone()[0]
        rows = c.execute(
            "SELECT t.id, t.title, t.score_breakdown, t.status, count(ts.source_id) FROM topics t "
            "LEFT JOIN topic_sources ts ON ts.topic_id=t.id WHERE t.qa IS NULL GROUP BY t.id ORDER BY t.score DESC LIMIT %s",
            (batch,)).fetchall()
        for tid, title, bd, status, n_src in rows:
            passed, new_status, reasons, checks = check(title, bd or {}, n_src, rules)
            # QA can hold a topic back but never promote it past its score class.
            base = {"reject": "archived", "research_further": "research"}.get((bd or {}).get("class"), "candidate")
            if passed or base == "archived":
                new_status = base if new_status != "rejected" else "rejected"
            c.execute("UPDATE topics SET qa=%s, status=%s WHERE id=%s",
                      (Jsonb({"passed": passed, "reasons": reasons, "checks": checks, "version": 1}), new_status, tid))
            out["checked"] += 1
            out["passed" if passed else ("rejected" if new_status == "rejected" else "research")] += 1
    return out
