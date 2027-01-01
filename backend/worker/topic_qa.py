"""Topic QA stage: deterministic checks on scored topics (brief section 5). No LLM, no network,
except the channel-fit check for channels that turn on strategy.fit_check (one small-model request per channel).

Pulls up to `batch` topics with qa IS NULL. Pass -> stays 'candidate' (ready for human approval).
Fail -> 'research' (needs more material) or 'rejected' (sensitive / not advertiser friendly), with reasons.
Claim extraction and cross-source fact checking need the local LLM and join in Phase 4.
"""
import json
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


FIT_SCHEMA = {"type": "object", "properties": {"fits": {"type": "array", "items": {"type": "integer"}}}, "required": ["fits"]}


def fit_prompt(channel, topics):
    """One request for a whole batch: which of these titles make a good video for this channel. Pure."""
    strat = channel["strategy"] or {}
    return [{"role": "system", "content": "You pick topics for one YouTube channel. Be strict: when unsure, leave it out."},
            {"role": "user", "content":
             f"Channel: {channel['name']}. {channel['description'] or ''}\nAngle: {strat.get('angle', '')}\n\n"
             "Which of these topics would make a good short video for this channel's audience, on the channel's subject? "
             "Leave out songs, albums, films, TV shows, fictional or mythical characters, sexual or fetish topics, and anything off the subject.\n\n"
             + "\n".join(f"{tid}: {title}" for tid, title in topics)
             + '\n\nAnswer with JSON: {"fits": [the numbers of the topics that fit]}'}]


def fits(c, channel, topics):
    """Ids of the topics that fit the channel, from the small model. Raises llm.BudgetWait when no model can answer."""
    import llm  # not at the top: the rule checks above stay free of network and settings
    text, _ = llm.complete(c, "writer", fit_prompt(channel, topics), max_tokens=400, task="topic_fit", temperature=0, schema=FIT_SCHEMA)
    return {int(x) for x in json.loads(text[text.find("{"):text.rfind("}") + 1])["fits"]}


def run(payload):
    batch = int(payload.get("batch", 200))
    out = {"checked": 0, "passed": 0, "research": 0, "rejected": 0, "off_niche": 0}
    with psycopg.connect(os.environ["DATABASE_URL"]) as c:
        rules = c.execute("SELECT value FROM settings WHERE key='topic_qa'").fetchone()[0]
        rows = c.execute(
            "SELECT t.id, t.title, t.score_breakdown, t.status, count(ts.source_id), t.channel_id FROM topics t "
            "LEFT JOIN topic_sources ts ON ts.topic_id=t.id WHERE t.qa IS NULL GROUP BY t.id ORDER BY t.score DESC LIMIT %s",
            (batch,)).fetchall()
        # Channels with fit_check: their topics also go past the small model, one request per channel per run.
        # If it can't answer, those topics keep qa NULL and wait for the next run: nothing unchecked gets through.
        fit, waited = {}, None   # channel -> {topic id: fits?}, only for the topics judged this run
        for ch in c.execute("SELECT id, name, description, strategy FROM channels WHERE (strategy->>'fit_check')::boolean").fetchall():
            channel = dict(zip(["id", "name", "description", "strategy"], ch))
            mine = [(r[0], r[1]) for r in rows if r[5] == channel["id"]][:60]
            fit[channel["id"]] = {}
            if mine:
                try:
                    good = fits(c, channel, mine)
                    fit[channel["id"]] = {tid: tid in good for tid, _ in mine}
                except Exception as e:  # BudgetWait, a bad reply: try again next run
                    waited = e
        for tid, title, bd, status, n_src, ch_id in rows:
            if ch_id in fit and tid not in fit[ch_id]:
                continue  # not judged this run: stays qa NULL
            passed, new_status, reasons, checks = check(title, bd or {}, n_src, rules)
            if ch_id in fit:
                checks["fits_channel"] = fit[ch_id][tid]
                if not checks["fits_channel"]:
                    passed, new_status, reasons = False, "archived", reasons + ["fits_channel"]
                    out["off_niche"] += 1
            # QA can hold a topic back but never promote it past its score class.
            base = {"reject": "archived", "research_further": "research"}.get((bd or {}).get("class"), "candidate")
            if passed or base == "archived":
                new_status = base if new_status not in ("rejected", "archived") else new_status
            c.execute("UPDATE topics SET qa=%s, status=%s WHERE id=%s",
                      (Jsonb({"passed": passed, "reasons": reasons, "checks": checks, "version": 1}), new_status, tid))
            out["checked"] += 1
            if checks.get("fits_channel", True):
                out["passed" if passed else ("rejected" if new_status == "rejected" else "research")] += 1
        c.commit()
    if waited:  # the rule checks are saved; the job waits instead of asking the bridge again every minute
        import llm
        from datetime import datetime, timedelta, timezone
        if isinstance(waited, llm.BudgetWait):
            raise waited
        raise llm.BudgetWait(f"topic fit check: {type(waited).__name__}: {waited}"[:300], datetime.now(timezone.utc) + timedelta(minutes=15), broken=True)
    return out
