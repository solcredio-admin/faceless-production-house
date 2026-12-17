"""Phase 9: Multi-Signal Trend Radar + Educational Outlier & Formula Extractor.

1. Trend Radar (`run_radar`): pulls rising signals from Google Trends public RSS, Hacker News API,
   Reddit educational communities, arXiv / NASA / Smithsonian / ScienceDaily / Quanta RSS, and
   low-quota YouTube `videos.list chart=mostPopular` (1 unit/category) into the shared `trends` pool.
   Decouples timely topics from mandatory Wikipedia matches: topics backed by >=2 trusted
   primary/secondary sources enter production directly without waiting for a Wikipedia spike.

2. Outlier Extractor (`run_outliers`): monitors benchmark educational channels using low-quota
   `playlistItems.list` + `videos.list` batches (2 units/channel) to detect videos earning
   >=3x their channel's median views, extracts *structural patterns only* (never scripts or footage),
   and maps or drafts versioned entries in `formulas`.
"""
import html
import json
import math
import os
import re
import statistics
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import date, datetime, timedelta, timezone

import psycopg
from psycopg.types.json import Jsonb

import formulas
import research

UA = os.environ.get(
    "WIKI_USER_AGENT",
    "FPHouse-research/1.0 (https://github.com/solcredio-admin/faceless-production-house; low-volume research bot)",
)

TRUSTED_DOMAINS = (
    "gov",
    "edu",
    "britannica.com",
    "nationalgeographic.com",
    "smithsonianmag.com",
    "history.com",
    "arxiv.org",
    "nature.com",
    "science.org",
    "sciencedaily.com",
    "scientificamerican.com",
    "quantamagazine.org",
    "technologyreview.com",
    "arstechnica.com",
    "wired.com",
    "theverge.com",
    "techcrunch.com",
    "venturebeat.com",
    "reuters.com",
    "apnews.com",
    "bbc.com",
    "bbc.co.uk",
    "npr.org",
    "pbs.org",
    "wikipedia.org",
    "openai.com",
    "anthropic.com",
    "blog.google",
    "deepmind.google",
)

EDU_KEYWORDS = re.compile(
    r"\b(?:why|how|science|scientist\w*|space|nasa|planet|star|galaxy|black hole|quantum|physics|"
    r"brain|mind|psycholog\w*|cognitive|bias|memory|history|ancient|empire|war|century|invent\w*|"
    r"discover\w*|study|research|experiment|ai|llm|algorithm|robot|dna|evolution|ocean|earth|"
    r"climate|energy|nuclear|math\w*|paradox|illusion|myth|actually|secret|mechanism|explained)\b",
    re.I,
)

EDU_SOURCES = {
    "nasa", "smithsonian", "sciencedaily", "arxiv_cs_ai", "arxiv_astro", "quantamagazine",
    "reddit:todayilearned", "reddit:explainlikeimfive", "reddit:science",
    "reddit:space", "reddit:history", "reddit:psychology", "wikipedia",
}


def is_trusted_source(url: str) -> bool:
    """True if url is HTTPS, non-PDF, and on a trusted primary/secondary educational or journalism domain. Pure."""
    if not url:
        return False
    try:
        u = urllib.parse.urlparse(url)
    except Exception:
        return False
    host = (u.hostname or "").lower()
    if u.scheme != "https" or not host or u.path.lower().endswith(".pdf"):
        return False
    return any(host == d or host.endswith("." + d) for d in TRUSTED_DOMAINS)


def _domain(url: str) -> str:
    try:
        return (urllib.parse.urlparse(url).hostname or "").lower().removeprefix("www.")
    except Exception:
        return ""


def _strip_html(text: str) -> str:
    return " ".join(html.unescape(re.sub(r"<[^>]+>", " ", text or "")).split())


def _http_get(url: str, timeout: int = 15) -> bytes | None:
    try:
        req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json, application/xml, text/xml, */*"})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.read(2_000_000)
    except Exception:
        return None


# ---------- Pure signal parsers (unit-tested) ----------

def _parse_traffic(val: str) -> int:
    if not val:
        return 0
    m = re.search(r"([\d,]+)\s*([kKmM])?", val)
    if not m:
        return 0
    n = int(m.group(1).replace(",", ""))
    suf = (m.group(2) or "").lower()
    if suf == "k":
        n *= 1_000
    elif suf == "m":
        n *= 1_000_000
    return n


def parse_google_trends_rss(xml_bytes: bytes) -> list[dict]:
    """Parse Google Trends public RSS feed into normalized signal dicts. Pure."""
    if not xml_bytes:
        return []
    try:
        root = ET.fromstring(xml_bytes)
    except Exception:
        return []
    out = []
    for item in root.iter():
        if item.tag.split("}")[-1] != "item":
            continue
        get = lambda name: next((c for c in item if c.tag.split("}")[-1] == name), None)
        title_el = get("title")
        title = _strip_html(title_el.text) if title_el is not None and title_el.text else ""
        if not title or len(title) < 3:
            continue
        traffic_el = get("approx_traffic")
        traffic = _parse_traffic(traffic_el.text if traffic_el is not None else "")
        link_el = get("link")
        link = (link_el.text or "").strip() if link_el is not None else ""
        # Collect nested <ht:news_item> trusted articles if present
        news_urls, summaries = [], []
        for child in item:
            if child.tag.split("}")[-1] == "news_item":
                nt = next((c.text for c in child if c.tag.split("}")[-1] == "news_item_title" and c.text), "")
                nu = next((c.text for c in child if c.tag.split("}")[-1] == "news_item_url" and c.text), "")
                if nt:
                    summaries.append(_strip_html(nt))
                if nu:
                    news_urls.append(nu.strip())
        score = round(research.clamp(45.0 + 14.0 * math.log10(max(traffic, 100) / 100.0)), 1) if traffic else 58.0
        primary_url = next((u for u in news_urls if is_trusted_source(u)), news_urls[0] if news_urls else link)
        out.append({
            "title": title,
            "summary": " ".join(summaries[:2])[:500],
            "source": "google_trends",
            "url": primary_url,
            "extra_urls": [u for u in news_urls if u != primary_url][:4],
            "publisher": _domain(primary_url) or "trends.google.com",
            "published_at": date.today().isoformat(),
            "metric": traffic,
            "metric_label": f"{traffic:,}+ searches" if traffic else "trending search",
            "score": score,
        })
    return out


def parse_hn_stories(items: list[dict], min_score: int = 80) -> list[dict]:
    """Convert Hacker News story JSON objects into trend signals. Pure."""
    out = []
    for it in items or []:
        if not isinstance(it, dict) or it.get("type") != "story":
            continue
        title = _strip_html(it.get("title") or "")
        url = (it.get("url") or "").strip()
        pts = int(it.get("score") or 0)
        if not title or pts < min_score:
            continue
        ts = it.get("time")
        pub = datetime.fromtimestamp(ts, tz=timezone.utc).date().isoformat() if ts else date.today().isoformat()
        sig_score = round(research.clamp(45.0 + 25.0 * math.log10(max(pts, 10) / 10.0)), 1)
        out.append({
            "title": title,
            "summary": title,
            "source": "hacker_news",
            "url": url or f"https://news.ycombinator.com/item?id={it.get('id', '')}",
            "extra_urls": [],
            "publisher": _domain(url) or "news.ycombinator.com",
            "published_at": pub,
            "metric": pts,
            "metric_label": f"{pts:,} HN points",
            "score": sig_score,
        })
    return out


def parse_reddit_listing(payload: dict, subreddit: str, min_ups: int = 150) -> list[dict]:
    """Convert a Reddit JSON listing response into trend signals. Pure."""
    out = []
    children = (payload or {}).get("data", {}).get("children", [])
    for ch in children:
        d = ch.get("data") or {}
        if d.get("stickied") or d.get("over_18"):
            continue
        raw_title = _strip_html(d.get("title") or "")
        # Strip TIL / ELI5 prefixes cleanly
        title = re.sub(r"^(?:TIL|ELI5|Today I Learned)\s*[:\-–—]?\s*(?:that\s+)?", "", raw_title, flags=re.I).strip()
        ups = int(d.get("ups") or d.get("score") or 0)
        if not title or len(title) < 12 or ups < min_ups:
            continue
        url = (d.get("url") or "").strip()
        permalink = f"https://www.reddit.com{d.get('permalink', '')}"
        created = d.get("created_utc")
        pub = datetime.fromtimestamp(created, tz=timezone.utc).date().isoformat() if created else date.today().isoformat()
        sig_score = round(research.clamp(42.0 + 22.0 * math.log10(max(ups, 50) / 50.0)), 1)
        out.append({
            "title": title[:220],
            "summary": (_strip_html(d.get("selftext") or "") or title)[:500],
            "source": f"reddit:{subreddit}",
            "url": url if url.startswith("https://") else permalink,
            "extra_urls": [permalink] if url.startswith("https://") and url != permalink else [],
            "publisher": _domain(url) or "reddit.com",
            "published_at": pub,
            "metric": ups,
            "metric_label": f"{ups:,} upvotes on r/{subreddit}",
            "score": sig_score,
        })
    return out


def parse_edu_rss(xml_bytes: bytes, source_name: str, max_age_days: int = 7) -> list[dict]:
    """Parse an educational/science RSS or Atom feed into trend signals. Pure."""
    if not xml_bytes:
        return []
    try:
        root = ET.fromstring(xml_bytes)
    except Exception:
        return []
    cutoff = date.today() - timedelta(days=max_age_days)
    out = []
    for it in root.iter():
        tag = it.tag.split("}")[-1]
        if tag not in ("item", "entry"):
            continue
        get = lambda name: next((c for c in it if c.tag.split("}")[-1] == name), None)
        title_el = get("title")
        title = _strip_html(title_el.text) if title_el is not None and title_el.text else ""
        link_el = get("link")
        link = (link_el.text or link_el.get("href") or "").strip() if link_el is not None else ""
        desc_el = get("description") if get("description") is not None else get("summary") if get("summary") is not None else get("content")
        summary = _strip_html(desc_el.text)[:500] if desc_el is not None and desc_el.text else ""
        d = get("pubDate") if get("pubDate") is not None else get("published") if get("published") is not None else get("updated")
        pub = None
        if d is not None and d.text:
            try:
                from email.utils import parsedate_to_datetime
                pub = parsedate_to_datetime(d.text).date() if "," in d.text else date.fromisoformat(d.text.strip()[:10])
            except Exception:
                pub = None
        if not title or not link or (pub is not None and pub < cutoff):
            continue
        age = max(0, (date.today() - pub).days) if pub else 2
        sig_score = 84.0 if age <= 1 else 74.0 if age <= 3 else 64.0
        out.append({
            "title": title[:220],
            "summary": summary or title,
            "source": source_name,
            "url": link,
            "extra_urls": [],
            "publisher": _domain(link) or source_name,
            "published_at": pub.isoformat() if pub else date.today().isoformat(),
            "metric": age,
            "metric_label": f"published {age}d ago ({source_name})",
            "score": sig_score,
        })
    return out


# ---------- Clustering, scoring, matching (pure, unit-tested) ----------

def _tokens(title: str) -> set[str]:
    return {w for w in research.norm(title).split() if len(w) >= 3}


def cluster_signals(raw_signals: list[dict]) -> list[dict]:
    """Merge multi-source mentions of the same rising topic. Pure."""
    clusters = []
    for sig in raw_signals:
        title = (sig.get("title") or "").strip()
        n = research.norm(title)
        if not n or len(n) < 4:
            continue
        toks = _tokens(title)
        matched = None
        for cl in clusters:
            if cl["normalized"] == n:
                matched = cl
                break
            if toks and cl["_tokens"]:
                shared = len(toks & cl["_tokens"])
                jaccard = shared / max(len(toks | cl["_tokens"]), 1)
                containment = shared / max(min(len(toks), len(cl["_tokens"])), 1)
                if jaccard >= 0.65 or (shared >= 2 and containment >= 0.75):
                    matched = cl
                    break
        if matched is None:
            matched = {
                "normalized": n,
                "title": title,
                "summary": sig.get("summary") or "",
                "signals": [],
                "_tokens": set(toks),
            }
            clusters.append(matched)
        else:
            if len(sig.get("summary") or "") > len(matched["summary"]):
                matched["summary"] = sig["summary"]
            matched["_tokens"] |= toks
        matched["signals"].append({
            "source": sig["source"],
            "url": sig.get("url", ""),
            "extra_urls": sig.get("extra_urls", []),
            "publisher": sig.get("publisher", ""),
            "published_at": sig.get("published_at"),
            "metric": sig.get("metric"),
            "metric_label": sig.get("metric_label", ""),
            "score": float(sig.get("score") or 50.0),
        })

    for cl in clusters:
        cl.pop("_tokens", None)
        sources = {s["source"] for s in cl["signals"]}
        urls = []
        for s in cl["signals"]:
            for u in [s.get("url", ""), *(s.get("extra_urls") or [])]:
                if u and u not in urls:
                    urls.append(u)
        trusted_urls = [u for u in urls if is_trusted_source(u)]
        trusted_domains = {_domain(u) for u in trusted_urls}
        cl["source_count"] = len(sources)
        cl["trusted_urls"] = trusted_urls
        cl["trusted_source_count"] = len(trusted_domains)
    return clusters


def score_trend(cluster: dict) -> dict:
    """Compute velocity_score, edu_score, trend_score, and human-readable why_scored. Pure."""
    sigs = cluster.get("signals") or []
    text = f"{cluster.get('title', '')} {cluster.get('summary', '')}"
    max_sig = max((float(s.get("score") or 50.0) for s in sigs), default=50.0)
    src_count = int(cluster.get("source_count") or len({s["source"] for s in sigs}) or 1)
    trusted_count = int(cluster.get("trusted_source_count") or 0)

    velocity = round(research.clamp(max_sig + (src_count - 1) * 12.0), 1)
    kw_hits = len({m.group(0).lower() for m in EDU_KEYWORDS.finditer(text)})
    edu_origin = any(s["source"] in EDU_SOURCES for s in sigs)
    edu = round(research.clamp(38.0 + min(kw_hits, 6) * 8.5 + (16.0 if edu_origin else 0.0)), 1)
    trust_score = 95.0 if trusted_count >= 2 else 70.0 if trusted_count == 1 else 35.0
    total = round(research.clamp(0.45 * velocity + 0.35 * edu + 0.20 * trust_score), 2)

    src_names = ", ".join(sorted({s["source"] for s in sigs})[:4])
    reasons = [f"{src_count} signal{'s' if src_count != 1 else ''} ({src_names})"]
    if trusted_count >= 2:
        reasons.append(f"{trusted_count} trusted sources (Wikipedia not required)")
    elif trusted_count == 1:
        reasons.append("1 trusted source")
    if kw_hits >= 2:
        reasons.append("strong educational hook")
    if velocity >= 80:
        reasons.append("high velocity")

    return {
        **cluster,
        "velocity_score": velocity,
        "edu_score": edu,
        "trend_score": total,
        "why_scored": " · ".join(reasons),
    }


def match_channels(cluster: dict, channels: list[dict]) -> list[str]:
    """Match a trend cluster to active channels using niche/category/query token overlap. Pure."""
    text = f"{cluster.get('title', '')} {cluster.get('summary', '')}".lower()
    t_words = set(re.findall(r"[a-z0-9]{3,}", text))
    scored = []
    for ch in channels:
        strat = ch.get("strategy") or {}
        excluded = [w.lower() for w in strat.get("excluded", [])]
        if any(w in text for w in excluded):
            continue
        bag = " ".join([
            ch.get("name") or "",
            ch.get("niche") or "",
            ch.get("description") or "",
            strat.get("category") or "",
            " ".join(strat.get("wikipedia_categories") or []),
            " ".join(strat.get("youtube_queries") or []),
            " ".join(strat.get("stock_fallbacks") or []),
        ]).lower()
        c_words = set(re.findall(r"[a-z0-9]{3,}", bag)) - research.STOP
        overlap = len(t_words & c_words)
        if overlap >= 2:
            scored.append((overlap, ch["id"]))
    scored.sort(key=lambda x: (-x[0], x[1]))
    return [cid for _, cid in scored[:3]]


def match_formula(cluster: dict, formula_list: list[dict]) -> str | None:
    """Select the best-fit active formula for a trend cluster based on structural cues. Pure."""
    if not formula_list:
        return None
    by_id = {f["id"]: f for f in formula_list}
    text = f"{cluster.get('title', '')} {cluster.get('summary', '')}".lower()
    if re.search(r"\b(?:myth|wrong|actually|lie|fake|misconception|not what you think|debunk)\b", text):
        if "myth-bust-contrast" in by_id:
            return "myth-bust-contrast"
    if re.search(r"\b(?:biggest|largest|fastest|heaviest|deepest|billion|trillion|million|light[- ]years?|scale)\b", text):
        if "scale-shock-comparison" in by_id:
            return "scale-shock-comparison"
    if re.search(r"\b(?:\d+\s+(?:reasons|ways|steps|stages|things|facts|secrets))\b", text):
        if "countdown-mechanism" in by_id:
            return "countdown-mechanism"
    if re.search(r"\b(?:1[0-9]{3}|20[0-2][0-9]|ancient|century|empire|historical|turning point|ago)\b", text):
        if "timeline-turning-point" in by_id:
            return "timeline-turning-point"
    if re.search(r"\b(?:what if|consequence|future|collapse|dependency|dread|unexpected|paradox)\b", text):
        if "counterintuitive-consequence" in by_id:
            return "counterintuitive-consequence"
    if "curiosity-gap-explainer" in by_id:
        return "curiosity-gap-explainer"
    return formula_list[0]["id"]


# ---------- YouTube quota tracking ----------

def youtube_quota_used_today(conn) -> int:
    row = conn.execute(
        "SELECT coalesce(sum((detail->>'units')::int), 0) FROM events "
        "WHERE entity='youtube_quota' AND action='spend' AND at > now() - interval '24 hours'"
    ).fetchone()
    return int(row[0] or 0) if row else 0


def record_youtube_quota(conn, units: int, op: str):
    conn.execute(
        "INSERT INTO events (actor, entity, entity_id, action, detail) VALUES ('trends', 'youtube_quota', %s, 'spend', %s)",
        (op, Jsonb({"units": int(units), "op": op})),
    )


# ---------- Educational Outlier & Formula Extractor (pure core + runner) ----------

def detect_outliers(videos: list[dict], min_ratio: float = 3.0, min_views: int = 50_000) -> list[dict]:
    """Given videos from one channel, return those earning >= min_ratio x channel median views. Pure."""
    if len(videos) < 3:
        return []
    view_counts = [int(v.get("views") or 0) for v in videos if int(v.get("views") or 0) > 0]
    if not view_counts:
        return []
    median_views = int(statistics.median(view_counts))
    if median_views <= 0:
        return []
    out = []
    for v in videos:
        views = int(v.get("views") or 0)
        ratio = round(views / median_views, 2)
        if views >= min_views and ratio >= min_ratio:
            out.append({**v, "channel_median_views": median_views, "outlier_ratio": ratio})
    out.sort(key=lambda x: -x["outlier_ratio"])
    return out


def extract_structural_pattern(video: dict) -> dict:
    """Analyze *structural patterns only* (hook archetype, title packaging, visual format, pacing).
    Never copies scripts or footage. Pure, unit-tested."""
    title = (video.get("title") or "").strip()
    t = title.lower()
    dur = int(video.get("duration_s") or 60)

    # Hook archetype
    if re.search(r"\b(?:myth|wrong|lie|actually|stop|never|don't|fake)\b", t):
        hook_archetype, hook_pattern = "myth_bust", "myth_vs_reality"
    elif re.search(r"\b(?:\d+\s*(?:million|billion|trillion|%|x|times)|biggest|largest|smallest|fastest|deepest|heaviest)\b", t):
        hook_archetype, hook_pattern = "scale_shock", "surprising_fact"
    elif re.search(r"\b(?:top\s*\d+|\d+\s+(?:things|ways|reasons|facts|secrets|levels|stages))\b", t):
        hook_archetype, hook_pattern = "countdown", "countdown"
    elif re.search(r"\b(?:what if|happens if|changed everything|ruined|saved)\b", t):
        hook_archetype, hook_pattern = "counterintuitive_consequence", "what_if"
    elif re.search(r"\b(?:history of|timeline|evolution of|1[0-9]{3}|20[0-2][0-9])\b", t):
        hook_archetype, hook_pattern = "timeline_hook", "imagine"
    else:
        hook_archetype, hook_pattern = "curiosity_gap", "question"

    # Title packaging pattern
    if re.search(r"\d", title):
        title_pattern = "numeric_anchor"
    elif re.search(r"\b(?:vs\.?|versus|not|instead of|better than|worse than)\b", t):
        title_pattern = "contrast_framing"
    elif re.search(r"^(?:why|how)\b", t):
        title_pattern = "why_mechanism"
    elif re.search(r"\b(?:what if|happens)\b", t):
        title_pattern = "what_if_consequence"
    else:
        title_pattern = "mystery_object"

    # Visual format & style hint
    if hook_archetype == "scale_shock":
        visual_format, visual_style, audio_mood = "scale_comparison", "blender-3d", "tense"
    elif hook_archetype == "timeline_hook":
        visual_format, visual_style, audio_mood = "timeline", "blender-3d", "warm"
    elif hook_archetype == "myth_bust":
        visual_format, visual_style, audio_mood = "comparison_split", "flat-2d", "upbeat"
    elif hook_archetype == "countdown":
        visual_format, visual_style, audio_mood = "stick_figure_explainer", "stick-figure", "upbeat"
    elif hook_archetype == "counterintuitive_consequence":
        visual_format, visual_style, audio_mood = "3d_cutaway", "vox-explainer", "tense"
    else:
        visual_format, visual_style, audio_mood = "diagram_breakdown", "vox-explainer", "curious"

    # Narrative pacing target (normalized for 45-60s Short execution)
    short_pacing = {
        "shot_length_s": 2.1 if dur <= 90 else 2.5,
        "beats": 5,
        "rehook_pct": 45,
        "target_words": 150,
    }

    formula_map = {
        "curiosity_gap": "curiosity-gap-explainer",
        "myth_bust": "myth-bust-contrast",
        "scale_shock": "scale-shock-comparison",
        "countdown": "countdown-mechanism",
        "counterintuitive_consequence": "counterintuitive-consequence",
        "timeline_hook": "timeline-turning-point",
    }

    return {
        "hook_archetype": hook_archetype,
        "hook_pattern": hook_pattern,
        "title_pattern": title_pattern,
        "visual_format": visual_format,
        "visual_style": visual_style,
        "audio_mood": audio_mood,
        "narrative_pacing": short_pacing,
        "suggested_formula_id": formula_map.get(hook_archetype, "curiosity-gap-explainer"),
    }


def _parse_iso_duration(dur: str) -> int:
    m = re.match(r"^PT(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?$", dur or "")
    if not m:
        return 0
    return int(m.group(1) or 0) * 3600 + int(m.group(2) or 0) * 60 + int(m.group(3) or 0)


# ---------- Promote trend into topics (decoupled from Wikipedia) ----------

def promote_trend(conn, trend_id: int, channel_id: str) -> dict:
    """Promote a rising trend into a channel's `topics` pool without requiring a Wikipedia match
    when backed by >=2 trusted primary/secondary sources."""
    row = conn.execute(
        "SELECT id, normalized, title, summary, signals, source_count, trusted_source_count, "
        "trend_score, velocity_score, edu_score, matched_formula_id, why_scored, wiki_article "
        "FROM trends WHERE id=%s",
        (trend_id,),
    ).fetchone()
    if not row:
        raise ValueError(f"no trend {trend_id}")
    tid, norm_t, title, summary, signals, src_cnt, trust_cnt, t_score, vel, edu, fid, why, wiki_art = row
    urls = []
    for s in signals or []:
        for u in [s.get("url", ""), *(s.get("extra_urls") or [])]:
            if u and is_trusted_source(u) and u not in urls:
                urls.append(u)
    if trust_cnt < 2 and not wiki_art:
        # Try a quick Wikipedia lookup as fallback when fewer than 2 trusted sources exist
        wiki_art = research.lookup_article(title)
        if wiki_art:
            conn.execute("UPDATE trends SET wiki_article=%s WHERE id=%s", (wiki_art, tid))

    comps = {
        "demand": {"score": float(edu), "evidence": f"Trend Radar multi-signal ({src_cnt} sources)", "measured": True},
        "trend": {"score": float(vel), "evidence": why or "rising across multi-signal radar", "measured": True},
        "competition": {"score": 65.0, "evidence": "timely trend radar topic", "measured": False},
        "monetization": {"score": 70.0, "evidence": "educational trend", "measured": False},
        "evergreen": {"score": 55.0, "evidence": "timely educational signal", "measured": False},
        "originality": {"score": 90.0, "evidence": "fresh from trend radar", "measured": True},
        "feasibility": {"score": 75.0, "evidence": "multi-source explainer", "measured": False},
        "reliability": {
            "score": 85.0 if len(urls) >= 2 else 70.0,
            "evidence": f"{len(urls)} trusted primary/secondary sources" + (f" + Wikipedia ({wiki_art})" if wiki_art else ""),
            "measured": True,
        },
    }
    score = round(research.clamp(float(t_score)), 2)
    cls = "priority" if score >= 75 else "approved_candidate"
    bd = {
        "class": cls,
        "components": comps,
        "source": "trend_radar",
        "article": wiki_art,
        "trend_id": tid,
        "why_scored": why,
        "trend_summary": summary or title,
        "trusted_sources": urls[:5],
        "formula_id": fid,
    }
    inserted = conn.execute(
        "INSERT INTO topics (channel_id, title, normalized, status, score, score_breakdown, trend_id, formula_id) "
        "VALUES (%s,%s,%s,'candidate',%s,%s,%s,%s) "
        "ON CONFLICT (channel_id, normalized) DO NOTHING RETURNING id",
        (channel_id, title, norm_t, score, Jsonb(bd), tid, fid),
    ).fetchone()
    if not inserted:
        return {"promoted": False, "reason": "duplicate topic in channel"}
    topic_id = inserted[0]
    all_urls = list(urls[:5])
    if wiki_art:
        all_urls.append(f"https://en.wikipedia.org/wiki/{urllib.parse.quote(wiki_art.replace(' ', '_'))}")
    for u in all_urls:
        sid = conn.execute(
            "INSERT INTO sources (url, publisher) VALUES (%s,%s) ON CONFLICT (url) DO UPDATE SET retrieved_at=now() RETURNING id",
            (u, _domain(u) or "unknown"),
        ).fetchone()[0]
        conn.execute("INSERT INTO topic_sources VALUES (%s,%s) ON CONFLICT DO NOTHING", (topic_id, sid))
    conn.execute("UPDATE trends SET status='promoted', last_seen_at=now() WHERE id=%s", (tid,))
    return {"promoted": True, "topic_id": topic_id, "channel_id": channel_id, "trend_id": tid}


# ---------- Job entry points ----------

def run_radar(payload=None):
    """Job handler `trend_radar`: collect multi-signal trends, score, match formulas/channels, promote top items."""
    payload = payload or {}
    with psycopg.connect(os.environ["DATABASE_URL"]) as c:
        row = c.execute("SELECT value FROM settings WHERE key='trends'").fetchone()
        cfg = row[0] if row else {}
        channels = [
            {"id": r[0], "name": r[1], "niche": r[2], "description": r[3], "strategy": r[4]}
            for r in c.execute("SELECT id, name, niche, description, strategy FROM channels WHERE status='active'").fetchall()
        ]
        active_f = formulas.active_formulas(c)
        yt_auth = research.youtube_auth(c)
        yt_used = youtube_quota_used_today(c)
        yt_budget = int(cfg.get("youtube_daily_quota_budget", 400))

    raw = []
    source_counts = {}

    # 1. Google Trends public RSS
    for url in cfg.get("google_trends_rss", []):
        items = parse_google_trends_rss(_http_get(url))
        raw.extend(items)
        source_counts["google_trends"] = source_counts.get("google_trends", 0) + len(items)

    # 2. Educational / Science / History RSS (NASA, Smithsonian, ScienceDaily, arXiv, Quanta)
    for feed in cfg.get("edu_rss", []):
        items = parse_edu_rss(_http_get(feed["url"]), feed["name"])
        raw.extend(items)
        source_counts[feed["name"]] = len(items)

    # 3. Hacker News top stories (official Firebase API)
    hn_ids_raw = _http_get("https://hacker-news.firebaseio.com/v0/topstories.json")
    if hn_ids_raw:
        try:
            ids = json.loads(hn_ids_raw)[:25]
            hn_items = []
            for sid in ids:
                b = _http_get(f"https://hacker-news.firebaseio.com/v0/item/{sid}.json", timeout=8)
                if b:
                    hn_items.append(json.loads(b))
            parsed_hn = parse_hn_stories(hn_items)
            raw.extend(parsed_hn)
            source_counts["hacker_news"] = len(parsed_hn)
        except Exception:
            pass

    # 4. Reddit educational communities (public JSON with polite User-Agent)
    for sub in cfg.get("reddit_subreddits", []):
        b = _http_get(f"https://www.reddit.com/r/{sub}/hot.json?limit=15", timeout=12)
        if b:
            try:
                parsed_r = parse_reddit_listing(json.loads(b), sub)
                raw.extend(parsed_r)
                source_counts[f"reddit:{sub}"] = len(parsed_r)
            except Exception:
                pass

    # 5. Low-quota YouTube mostPopular (1 unit per category, strictly within daily budget)
    yt_spent = 0
    if yt_auth:
        for cat_id in cfg.get("youtube_popular_categories", []):
            if yt_used + yt_spent + 1 > yt_budget:
                break
            try:
                vids = research.youtube_popular(cat_id, yt_auth)
                yt_spent += 1
                for title, link, pub in vids[:15]:
                    raw.append({
                        "title": title,
                        "summary": title,
                        "source": f"youtube:cat{cat_id}",
                        "url": link,
                        "extra_urls": [],
                        "publisher": "youtube.com",
                        "published_at": pub.isoformat() if pub else date.today().isoformat(),
                        "metric": 1,
                        "metric_label": f"YouTube popular cat {cat_id}",
                        "score": 72.0,
                    })
                source_counts[f"youtube:cat{cat_id}"] = len(vids[:15])
            except Exception:
                pass

    clusters = [score_trend(cl) for cl in cluster_signals(raw)]
    clusters.sort(key=lambda x: -x["trend_score"])

    upserted, promoted = 0, 0
    promote_min = float(cfg.get("promote_min_score", 68))
    max_promote = int(cfg.get("max_promote_per_run", 6))

    with psycopg.connect(os.environ["DATABASE_URL"]) as c:
        if yt_spent > 0:
            record_youtube_quota(c, yt_spent, "trend_radar_popular")
        # Expire old trends
        c.execute("UPDATE trends SET status='expired' WHERE status='active' AND expires_at < now()")
        for cl in clusters[:80]:
            matched_ch = match_channels(cl, channels)
            matched_fid = match_formula(cl, active_f)
            row = c.execute(
                "INSERT INTO trends (normalized, title, summary, signals, source_count, trusted_source_count, "
                "trend_score, velocity_score, edu_score, matched_channels, matched_formula_id, why_scored) "
                "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) "
                "ON CONFLICT (normalized) DO UPDATE SET "
                "summary = COALESCE(NULLIF(EXCLUDED.summary, ''), trends.summary), "
                "signals = EXCLUDED.signals, source_count = EXCLUDED.source_count, "
                "trusted_source_count = EXCLUDED.trusted_source_count, trend_score = EXCLUDED.trend_score, "
                "velocity_score = EXCLUDED.velocity_score, edu_score = EXCLUDED.edu_score, "
                "matched_channels = EXCLUDED.matched_channels, matched_formula_id = EXCLUDED.matched_formula_id, "
                "why_scored = EXCLUDED.why_scored, last_seen_at = now(), "
                "expires_at = now() + interval '7 days', "
                "status = CASE WHEN trends.status='expired' THEN 'active' ELSE trends.status END "
                "RETURNING id, status",
                (
                    cl["normalized"], cl["title"], cl["summary"], Jsonb(cl["signals"]),
                    cl["source_count"], cl["trusted_source_count"], cl["trend_score"],
                    cl["velocity_score"], cl["edu_score"], matched_ch, matched_fid, cl["why_scored"],
                ),
            ).fetchone()
            upserted += 1
            tid, st = row
            if (
                st == "active"
                and promoted < max_promote
                and matched_ch
                and cl["trend_score"] >= promote_min
                and cl["trusted_source_count"] >= 2
            ):
                res = promote_trend(c, tid, matched_ch[0])
                if res.get("promoted"):
                    promoted += 1
        c.commit()

    return {
        "raw_signals": len(raw),
        "clusters": len(clusters),
        "upserted": upserted,
        "promoted": promoted,
        "youtube_units_spent": yt_spent,
        "sources": source_counts,
    }


def run_outliers(payload=None):
    """Job handler `outlier_scan`: scan benchmark educational channels for >=3x median view outliers
    and extract structural formulas within strict YouTube quota."""
    payload = payload or {}
    with psycopg.connect(os.environ["DATABASE_URL"]) as c:
        row = c.execute("SELECT value FROM settings WHERE key='trends'").fetchone()
        cfg = row[0] if row else {}
        auth = research.youtube_auth(c)
        yt_used = youtube_quota_used_today(c)
        yt_budget = int(cfg.get("youtube_daily_quota_budget", 400))

    if not auth:
        return {"skipped": "no YouTube auth configured", "outliers_found": 0}

    min_ratio = float(cfg.get("min_outlier_ratio", 3.0))
    min_views = int(cfg.get("min_outlier_views", 50_000))
    benchmarks = cfg.get("benchmark_channels", [])
    yt_spent = 0
    found_all = []

    for ch in benchmarks:
        playlist_id = ch.get("uploads_playlist")
        if not playlist_id or yt_used + yt_spent + 2 > yt_budget:
            continue
        try:
            pl = research.youtube_get(
                "playlistItems",
                {"part": "contentDetails", "playlistId": playlist_id, "maxResults": 30},
                auth,
            )
            yt_spent += 1
            vids = [i["contentDetails"]["videoId"] for i in pl.get("items", []) if i.get("contentDetails", {}).get("videoId")]
            if not vids:
                continue
            details = research.youtube_get(
                "videos",
                {"part": "snippet,statistics,contentDetails", "id": ",".join(vids[:30])},
                auth,
            )
            yt_spent += 1
            parsed = []
            for item in details.get("items", []):
                sn = item.get("snippet") or {}
                st = item.get("statistics") or {}
                cd = item.get("contentDetails") or {}
                parsed.append({
                    "video_id": item["id"],
                    "channel_handle": ch.get("handle") or ch.get("name") or playlist_id,
                    "channel_title": ch.get("name") or sn.get("channelTitle") or "",
                    "title": html.unescape(sn.get("title") or ""),
                    "url": f"https://www.youtube.com/watch?v={item['id']}",
                    "published_at": sn.get("publishedAt"),
                    "views": int(st.get("viewCount") or 0),
                    "duration_s": _parse_iso_duration(cd.get("duration") or ""),
                })
            for out in detect_outliers(parsed, min_ratio=min_ratio, min_views=min_views):
                out["extracted_pattern"] = extract_structural_pattern(out)
                found_all.append(out)
        except Exception:
            continue

    stored = 0
    with psycopg.connect(os.environ["DATABASE_URL"]) as c:
        if yt_spent > 0:
            record_youtube_quota(c, yt_spent, "outlier_scan")
        existing_fids = {r[0] for r in c.execute("SELECT id FROM formulas").fetchall()}
        for out in found_all:
            pat = out["extracted_pattern"]
            fid = pat.get("suggested_formula_id")
            if fid not in existing_fids:
                fid = None
            c.execute(
                "INSERT INTO outlier_videos (platform, video_id, channel_handle, channel_title, title, url, "
                "published_at, views, channel_median_views, outlier_ratio, duration_s, extracted_pattern, formula_id) "
                "VALUES ('youtube',%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) "
                "ON CONFLICT (video_id) DO UPDATE SET "
                "views = EXCLUDED.views, channel_median_views = EXCLUDED.channel_median_views, "
                "outlier_ratio = EXCLUDED.outlier_ratio, extracted_pattern = EXCLUDED.extracted_pattern, "
                "formula_id = COALESCE(outlier_videos.formula_id, EXCLUDED.formula_id), analyzed_at = now()",
                (
                    out["video_id"], out["channel_handle"], out["channel_title"], out["title"], out["url"],
                    out["published_at"], out["views"], out["channel_median_views"], out["outlier_ratio"],
                    out["duration_s"], Jsonb(pat), fid,
                ),
            )
            stored += 1
        c.commit()

    return {
        "channels_scanned": len(benchmarks),
        "outliers_found": stored,
        "youtube_units_spent": yt_spent,
    }
