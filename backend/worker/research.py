"""Research job: collect candidate topics for one channel, score them deterministically, store evidence.

Sources: Wikipedia category members (evergreen subjects), curated RSS feeds and the most viewed recent YouTube
videos in the channel's categories (timely subjects, each linked to a Wikipedia article so demand can be
measured). Demand and momentum come from Wikimedia pageviews. YouTube (trending and competition) is read with
YOUTUBE_API_KEY or a connected channel's sign-in; without either, Wikipedia and RSS still work.
No LLM anywhere in this file.
"""
import html, json, math, os, random, re, time, urllib.parse, urllib.request
import xml.etree.ElementTree as ET
from datetime import date, timedelta
from email.utils import parsedate_to_datetime

import psycopg
from psycopg.types.json import Jsonb

UA = os.environ.get(
    "WIKI_USER_AGENT",
    "FPHouse-research/1.0 (https://github.com/solcredio-admin/faceless-production-house; low-volume research bot)",
)
WIKI_API = "https://en.wikipedia.org/w/api.php"
PV_API = "https://wikimedia.org/api/rest_v1/metrics/pageviews/per-article/en.wikipedia/all-access/user"
_last = [0.0]
STOP = {"the", "a", "an", "of", "and", "in", "on", "for", "to", "how", "why", "what"}


def norm(title: str) -> str:
    words = re.sub(r"[^a-z0-9 ]+", " ", title.lower()).split()
    return " ".join(w for w in words if w not in STOP)


def clamp(x, lo=0.0, hi=100.0):
    return max(lo, min(hi, x))


def fetch(url, wiki=True):
    """GET with a 1 request/second throttle for Wikimedia and backoff on 429/5xx."""
    for attempt in range(4):
        if wiki:
            wait = _last[0] + 1.1 - time.time()
            if wait > 0:
                time.sleep(wait)
            _last[0] = time.time()
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": UA}), timeout=20) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return None
            if e.code in (429, 500, 502, 503) and attempt < 3:
                time.sleep(int(e.headers.get("Retry-After") or 0) or 5 * 3 ** attempt)
                continue
            raise
        except (urllib.error.URLError, TimeoutError, ConnectionError):  # network blip: back off, retry
            if attempt < 3:
                time.sleep(5 * 3 ** attempt)
                continue
            raise
    return None


def wiki(params):
    b = fetch(WIKI_API + "?" + urllib.parse.urlencode({**params, "format": "json", "formatversion": 2}))
    return json.loads(b) if b else {}


LIST_ARTICLE = re.compile(r"^(List|Lists|Index|Outline|Timeline|Glossary) of\b")


def _members(c, cat):
    """Pages + subcategories of one category, cached for 7 days (category membership changes slowly)."""
    row = c.execute("SELECT pages, subcats FROM wiki_category_cache WHERE category=%s AND fetched_at > now() - interval '7 days'", (cat,)).fetchone()
    if row:
        return row[0], row[1]
    d = wiki({"action": "query", "list": "categorymembers", "cmtitle": f"Category:{cat}", "cmtype": "page|subcat", "cmlimit": 500})
    ms = d.get("query", {}).get("categorymembers", [])
    pages = [m["title"] for m in ms if m.get("ns") == 0 and not LIST_ARTICLE.match(m["title"])]
    subcats = [m["title"].split(":", 1)[1] for m in ms if m.get("ns") == 14]
    c.execute("INSERT INTO wiki_category_cache (category, pages, subcats) VALUES (%s,%s,%s) ON CONFLICT (category) DO UPDATE "
              "SET pages=EXCLUDED.pages, subcats=EXCLUDED.subcats, fetched_at=now()", (cat, Jsonb(pages), Jsonb(subcats)))
    c.commit()
    return pages, subcats


def category_pages(c, seeds, depth=1, max_subcats=10):
    """All article titles under the seed categories, one subcategory level deep by default."""
    titles, frontier = set(), [(s, 0) for s in seeds]
    while frontier:
        cat, lvl = frontier.pop(0)
        pages, subs = _members(c, cat)
        titles.update(pages)
        if lvl < depth:
            frontier += [(sc, lvl + 1) for sc in subs[:max_subcats]]
    return sorted(titles)


def batch_pageviews(titles, chunk=50):
    """60 days of daily views for up to 50 articles per request (vs one request per article). {title: [views...]}"""
    out = {}
    for i in range(0, len(titles), chunk):
        d = wiki({"action": "query", "prop": "pageviews", "pvipdays": 60, "titles": "|".join(titles[i:i + chunk])})
        for p in d.get("query", {}).get("pages", []):
            pv = p.get("pageviews") or {}
            if pv:
                out[p["title"]] = [v or 0 for _, v in sorted(pv.items())]
    return out


def min_views_for(demand_score):
    """Inverse of demand_score: 60-day views needed to reach a given demand score."""
    return int(10 ** (3 + demand_score / 100 * 3))


def page_lengths(titles):
    out = {}
    for i in range(0, len(titles), 50):
        d = wiki({"action": "query", "prop": "info", "titles": "|".join(titles[i:i + 50])})
        for p in d.get("query", {}).get("pages", []):
            if not p.get("missing"):
                out[p["title"]] = p.get("length", 0)
    return out


def search_article(q):
    d = wiki({"action": "query", "list": "search", "srsearch": q, "srlimit": 1})
    hits = d.get("query", {}).get("search", [])
    return hits[0]["title"] if hits else None


def clean_query(headline):
    """Strip YouTube/news clickbait wrappers so Wikipedia search finds the core subject. Pure."""
    q = re.sub(r"#\w+", " ", headline)
    q = re.sub(r"[\[(][^\]()]{1,40}[\])]", " ", q)
    q = re.split(r"\s*[|—–]\s*", q, maxsplit=1)[0]
    q = re.sub(r"^(?:why|how|what really happened (?:at|to|in)|what happened (?:at|to|in)|the truth about|the real story of|explained\s*:|watch\s*:)\s+", "", q.strip(), flags=re.I)
    q = re.sub(r"\b(?:explained|in \d+ (?:seconds|minutes)|you need to know|changed everything)\b.*$", "", q, flags=re.I)
    q = re.sub(r"[^\w\s'-]+", " ", q)
    q = " ".join(q.split())
    return q or headline.strip()


def lookup_article(headline):
    """Find a verified Wikipedia article matching a noisy headline, trying the cleaned subject first."""
    cleaned = clean_query(headline)
    art = search_article(cleaned)
    if art and mapping_ok(headline, art):
        return art
    if cleaned != headline.strip():
        art = search_article(headline)
        if art and mapping_ok(headline, art):
            return art
    return None


def pageviews(title, days=60):
    end = date.today() - timedelta(days=1)
    start = end - timedelta(days=days - 1)
    t = urllib.parse.quote(title.replace(" ", "_"), safe="")
    b = fetch(f"{PV_API}/{t}/daily/{start:%Y%m%d}00/{end:%Y%m%d}00")
    return [i["views"] for i in json.loads(b)["items"]] if b else []


def _strip_html(text):
    return " ".join(html.unescape(re.sub(r"<[^>]+>", " ", text or "")).split())


def rss_items(url, max_age_days=14):
    try:
        root = ET.fromstring(fetch(url, wiki=False) or b"<x/>")
    except Exception:
        return []
    items, cutoff = [], date.today() - timedelta(days=max_age_days)
    for it in root.iter():
        tag = it.tag.split("}")[-1]
        if tag not in ("item", "entry"):
            continue
        get = lambda name: next((c for c in it if c.tag.split("}")[-1] == name), None)
        title = _strip_html(get("title").text) if get("title") is not None else ""
        link_el = get("link")
        link = (link_el.text or link_el.get("href") or "").strip() if link_el is not None else ""
        desc_el = get("description") if get("description") is not None else get("summary") if get("summary") is not None else get("content")
        summary = _strip_html(desc_el.text)[:700] if desc_el is not None and desc_el.text else ""
        d = get("pubDate") if get("pubDate") is not None else get("published") if get("published") is not None else get("updated")
        try:
            pub = parsedate_to_datetime(d.text).date() if d is not None and "," in d.text else date.fromisoformat(d.text[:10]) if d is not None else None
        except Exception:
            pub = None
        if title and link and (pub is None or pub >= cutoff):
            items.append((title, link, pub, summary))
    return items


AI_NEWS_SIGNALS = re.compile(
    r"\b(?:ai|llm|agent|agents|gpt|claude|gemini|openai|anthropic|deepmind|copilot|model|reasoning|"
    r"assistant|chatbot|voice|video|coding|automation|neural|memory|privacy|deepfake|companion|brain|mind|psycholog\w*)\b",
    re.I,
)


def direct_news_scores(title, summary, pub):
    """Recency and AI-relevance scores for direct curated news items that predate Wikipedia articles. Pure."""
    age = max(0, (date.today() - pub).days) if pub else 3
    trend = 95.0 if age <= 2 else 85.0 if age <= 5 else 72.0
    hits = len(set(m.group(0).lower() for m in AI_NEWS_SIGNALS.finditer(f"{title} {summary}")))
    demand = round(clamp(56.0 + min(hits, 5) * 6.5 + (6.0 if age <= 2 else 0.0)), 1)
    return demand, trend, age


# ---------- scoring (pure functions, unit-tested) ----------

def mapping_ok(headline, article):
    """A headline may borrow an article's pageviews only if the article title is really in it:
    the whole title appears, or >= half of its words do including one word of 4+ letters."""
    a, h = set(norm(article).split()), set(norm(headline).split())
    shared = a & h
    return bool(a) and (shared == a or (len(shared) / len(a) >= 0.5 and any(len(w) >= 4 for w in shared)))


def demand_score(total_views_60d):
    """log scale: 1k views/60d -> 0, 1M -> 100."""
    return clamp((math.log10(max(total_views_60d, 1)) - 3) / 3 * 100)


def trend_score(daily):
    """Last 14 days vs the 46 before: 2x -> 100, flat -> 50, half -> 0."""
    if len(daily) < 28:
        return 50.0
    recent, prior = sum(daily[-14:]) / 14, sum(daily[:-14]) / len(daily[:-14])
    if prior <= 0:
        return 100.0 if recent > 0 else 50.0
    return clamp(50 + 50 * math.log2(max(recent / prior, 1e-9)))


def classify(score, th):
    if score >= th["priority"]:
        return "priority"
    if score >= th["approved"]:
        return "approved_candidate"
    if score >= th["research"]:
        return "research_further"
    return "reject"


COMPETITION_PER_DAY = 80   # a search costs 100 of the 10,000 free daily quota units


def competition_score(top_views):
    """Fewer views on the strongest recent videos means an easier field. 100 views or less = 100, 10M = 0. Pure."""
    if not top_views:
        return 90.0
    median = sorted(top_views)[len(top_views) // 2]
    return round(clamp(100 - 20 * (math.log10(median + 1) - 2)), 1)


_auth = [0.0, None]   # (checked at, request headers); a sign-in token lasts an hour


def youtube_auth(c):
    """Headers for Data API reads: the API key, else a connected channel's sign-in, else None."""
    key = os.environ.get("YOUTUBE_API_KEY")
    if key:
        return {"x-goog-api-key": key}   # header, so the key never appears in an error URL
    if time.time() - _auth[0] < 1800:
        return _auth[1]
    from publishing import YouTube
    _auth[0], _auth[1] = time.time(), None
    for (ref,) in c.execute("SELECT credential_ref FROM platform_accounts WHERE platform='youtube' ORDER BY id").fetchall():
        try:
            _auth[1] = {"Authorization": f"Bearer {YouTube().token({'credential_ref': ref})}"}
            break
        except Exception:
            continue   # expired or not connected: the watchdog already alerts
    return _auth[1]


def youtube_get(path, params, auth):
    req = urllib.request.Request(f"https://www.googleapis.com/youtube/v3/{path}?" + urllib.parse.urlencode(params), headers=auth)
    with urllib.request.urlopen(req, timeout=20) as r:
        return json.loads(r.read())


def youtube_search(query, auth, days, **extra):
    since = (date.today() - timedelta(days=days)).isoformat() + "T00:00:00Z"
    return youtube_get("search", {"q": query, "type": "video", "order": "viewCount", "publishedAfter": since, **extra}, auth).get("items", [])


def youtube_trending(query, auth):
    """(title, link, published) of the most viewed English videos of the last two weeks matching the query."""
    found = youtube_search(query, auth, 14, part="snippet", relevanceLanguage="en", maxResults=25)
    return [(html.unescape(i["snippet"]["title"]), f"https://www.youtube.com/watch?v={i['id']['videoId']}",
             date.fromisoformat(i["snippet"]["publishedAt"][:10])) for i in found]


def youtube_popular(category_id, auth, region="US"):
    """1-unit YouTube mostPopular chart for a video category (e.g. '28' Science & Tech, '27' Education)."""
    found = youtube_get("videos", {"part": "snippet", "chart": "mostPopular", "videoCategoryId": str(category_id),
                                   "regionCode": region, "maxResults": 25}, auth).get("items", [])
    return [(html.unescape(i["snippet"]["title"]), f"https://www.youtube.com/watch?v={i['id']}",
             date.fromisoformat(i["snippet"]["publishedAt"][:10])) for i in found]


def youtube_top_views(title, auth):
    ids = [i["id"]["videoId"] for i in youtube_search(title, auth, 90, part="id", maxResults=10)]
    if not ids:
        return []
    return [int(i["statistics"].get("viewCount", 0)) for i in youtube_get("videos", {"part": "statistics", "id": ",".join(ids)}, auth)["items"]]


def competition(c, title):
    """The competition component. Never fails research: no sign-in, no quota or an outage all stay neutral."""
    neutral = lambda why: {"score": 50.0, "evidence": f"not measured: {why}", "measured": False}
    auth = youtube_auth(c)
    if not auth:
        return neutral("connect a YouTube channel or set a Data API key")
    used = c.execute("SELECT count(*) FROM topics WHERE created_at > now() - interval '24 hours' "
                     "AND (score_breakdown->'components'->'competition'->>'measured')::boolean").fetchone()[0]
    if used >= COMPETITION_PER_DAY:
        return neutral("today's YouTube quota budget is used")
    try:
        views = youtube_top_views(title, auth)
    except Exception as e:
        return neutral(f"YouTube request failed ({type(e).__name__})")
    return {"score": competition_score(views), "measured": True,
            "evidence": f"{len(views)} recent videos on YouTube, median {sorted(views)[len(views) // 2]:,} views" if views else "no recent videos on YouTube"}


def total(components, weights):
    return round(sum(weights[k] * components[k]["score"] for k in weights) / sum(weights.values()), 2)


# ---------- job ----------

def run(payload):
    ch_id = payload["channel_id"]
    with psycopg.connect(os.environ["DATABASE_URL"]) as c:
        cfg = c.execute("SELECT value FROM settings WHERE key='topic_scoring'").fetchone()[0]
        row = c.execute("SELECT strategy, status FROM channels WHERE id=%s", (ch_id,)).fetchone()
        if not row:
            raise ValueError(f"no channel {ch_id}")
        strat, status = row
        if status == "retired":
            return {"skipped": "retired channel"}
        known = {r[0] for r in c.execute("SELECT normalized FROM topics WHERE channel_id=%s", (ch_id,))}

    # 1) candidates. Rank fresh articles by real 60-day demand (batched) instead of sampling at random:
    #    random sampling picked long-tail pages that failed QA's audience check and starved 3 of 4 channels.
    cands = []  # (title, kind, article, source_url, published)
    with psycopg.connect(os.environ["DATABASE_URL"]) as cc:
        qa_rules = cc.execute("SELECT value FROM settings WHERE key='topic_qa'").fetchone()[0]
        wiki_titles = category_pages(cc, strat.get("wikipedia_categories", []), int(cfg.get("subcategory_depth", 1)), int(cfg.get("max_subcats_per_seed", 10)))
    fresh = [t for t in wiki_titles if norm(t) not in known]
    pool = random.sample(fresh, min(len(fresh), int(cfg.get("candidate_pool_per_run", 600))))
    views_by_title = batch_pageviews(pool)
    floor = min_views_for(qa_rules["min_demand_score"])
    ranked = sorted((t for t, v in views_by_title.items() if sum(v) >= floor), key=lambda t: -sum(views_by_title[t]))
    for t in ranked[: int(payload.get("sample", cfg["per_run_wikipedia_sample"]))]:
        cands.append((t, "wikipedia", t, f"https://en.wikipedia.org/wiki/{urllib.parse.quote(t.replace(' ', '_'))}", None))
    rss_days = int(strat.get("rss_max_age_days", 14))
    for feed in strat.get("rss", []):
        for item in rss_items(feed, max_age_days=rss_days):
            title, link, pub, summary = item if len(item) == 4 else (*item, "")
            if norm(title) not in known:
                cands.append((title, "rss", None, link, pub, summary))
    youtube_note = None
    categories = strat.get("wikipedia_categories", [])
    yt_queries = strat.get("youtube_queries") or categories[:4]
    with psycopg.connect(os.environ["DATABASE_URL"]) as c:
        auth = youtube_auth(c)
    if auth and yt_queries:
        try:   # 100 quota units per channel run
            cands += [(t, "youtube", None, link, pub, "") for t, link, pub in youtube_trending("|".join(yt_queries[:4]), auth)]
        except Exception as e:
            youtube_note = f"trending not read ({type(e).__name__})"
    if auth and strat.get("youtube_category_id"):
        try:   # 1 quota unit: cheap popular chart for the channel's YouTube category
            seen_links = {cand[3] for cand in cands}
            cands += [(t, "youtube", None, link, pub, "") for t, link, pub in youtube_popular(strat["youtube_category_id"], auth) if link not in seen_links]
        except Exception:
            pass

    excluded = [w.lower() for w in strat.get("excluded", [])]
    lengths = page_lengths([cand[2] for cand in cands if cand[2]])
    stats = {"channel": ch_id, "candidates": len(cands), "inserted": 0, "duplicates": 0, "excluded": 0, "no_data": 0, "by_class": {},
             "fresh_articles": len(fresh), "pool_checked": len(pool), "above_audience_bar": len(ranked),
             "youtube": youtube_note or ("read" if auth else "not connected")}

    with psycopg.connect(os.environ["DATABASE_URL"]) as c:
        for cand in cands:
            try:
                _score_one(c, cand, ch_id, strat, cfg, excluded, lengths, stats, views_by_title)
            except Exception as e:  # one bad candidate must not sink the run; the rest still get scored
                c.rollback()
                stats["errors"] = stats.get("errors", 0) + 1
                stats["last_error"] = f"{type(e).__name__}: {e}"[:200]
    if stats.get("errors", 0) >= max(5, len(cands) // 2):  # mostly failing: let the queue retry and alert
        raise RuntimeError(f"{stats['errors']} of {len(cands)} candidates failed; last: {stats['last_error']}")
    if not stats["inserted"]:
        stats["categories"] = grow_categories(ch_id)
    return stats


CATEGORY_SCHEMA = {"type": "object", "properties": {"categories": {"type": "array", "items": {"type": "string"}}}, "required": ["categories"]}
MAX_CATEGORIES = 40


def grow_categories(ch_id, min_pages=15, every_h=12):
    """A run that found nothing new has used up its categories: the small model suggests more, and each one
    that exists on Wikipedia with enough articles joins the channel. At most once per every_h per channel."""
    import llm  # not at the top: research runs without the bridge otherwise
    with psycopg.connect(os.environ["DATABASE_URL"]) as c:
        name, desc, strat = c.execute("SELECT name, description, strategy FROM channels WHERE id=%s", (ch_id,)).fetchone()
        have = strat.get("wikipedia_categories") or []
        if len(have) >= MAX_CATEGORIES:
            return "full"
        if c.execute("SELECT 1 FROM events WHERE entity='channel' AND entity_id=%s AND action='categories_grown' "
                     "AND at > now() - make_interval(hours => %s)", (ch_id, every_h)).fetchone():
            return "grown recently"
        prompt = (f"YouTube channel: {name}. {desc or ''}\nAngle: {strat.get('angle', '')}\n"
                  f"It finds topics in these English Wikipedia categories, and has used up their popular articles:\n{'; '.join(have)}\n\n"
                  "Suggest 10 more English Wikipedia category names (exact names, without 'Category:') on the same subject, "
                  "each holding many well-known articles this audience would watch a short video about. No songs, films or fiction. "
                  'Answer with JSON: {"categories": [...]}')
        try:
            text, _ = llm.complete(c, "writer", [{"role": "user", "content": prompt}], max_tokens=500, task="category_ideas", temperature=0.3, schema=CATEGORY_SCHEMA)
            ideas = json.loads(text[text.find("{"):text.rfind("}") + 1])["categories"]
        except Exception as e:  # out of allowance or a bad reply: the next run that finds nothing asks again
            return f"not grown ({type(e).__name__})"
        added = []
        for cat in ideas:
            cat = str(cat).removeprefix("Category:").strip()
            if not cat or cat in have or cat in added or len(have) + len(added) >= MAX_CATEGORIES:
                continue
            pages, subs = _members(c, cat)
            if len(pages) + 10 * len(subs) >= min_pages:
                added.append(cat)
        if added:
            c.execute("UPDATE channels SET strategy = jsonb_set(strategy, '{wikipedia_categories}', %s) WHERE id=%s", (Jsonb(have + added), ch_id))
        c.execute("INSERT INTO events (actor, entity, entity_id, action, detail) VALUES ('research','channel',%s,'categories_grown',%s)",
                  (ch_id, Jsonb({"added": added, "suggested": ideas[:10]})))
        return added


def _score_one(c, cand, ch_id, strat, cfg, excluded, lengths, stats, views_by_title=None):
            title, kind, article, src, pub, summary = cand if len(cand) == 6 else (*cand, "")
            trending = None
            direct_news = False
            if kind == "youtube":   # the topic is the encyclopedic subject, not the video's clickbait title
                article = lookup_article(title)
                if not article or LIST_ARTICLE.match(article):
                    stats["no_data"] += 1
                    return
                trending = src
                if any(w in title.lower() for w in excluded):
                    stats["excluded"] += 1
                    return
                title, src = article, f"https://en.wikipedia.org/wiki/{urllib.parse.quote(article.replace(' ', '_'))}"
            n = norm(title)
            hit = next((w for w in excluded if w in title.lower()), None)
            if hit:
                stats["excluded"] += 1
                return
            sim = c.execute("SELECT coalesce(max(similarity(normalized, %s)), 0) FROM topics WHERE channel_id=%s", (n, ch_id)).fetchone()[0]
            if sim >= cfg["duplicate_similarity"]:
                stats["duplicates"] += 1
                return
            if kind == "rss":
                article = lookup_article(title)
            if article and article not in lengths:
                lengths.update(page_lengths([article]))
            views = (views_by_title or {}).get(article) or (pageviews(article) if article else [])
            if not views:
                if kind == "rss" and strat.get("direct_news") and (summary or len(title) >= 20):
                    direct_news = True
                else:
                    stats["no_data"] += 1
                    return
            if direct_news:
                dem, tr, age = direct_news_scores(title, summary, pub)
                demand_comp = {"score": dem, "evidence": f"curated AI news ({age}d old, {len(summary)} chars summary)", "measured": True}
                trend_comp = {"score": tr, "evidence": f"published {pub.isoformat() if pub else 'recently'}", "measured": True}
                rel_comp = {"score": 75.0, "evidence": f"curated publisher feed ({len(summary)} bytes summary)", "measured": True}
            else:
                demand_comp = {"score": demand_score(sum(views)), "evidence": f"{sum(views):,} Wikipedia views in 60 days ({article})", "measured": True}
                trend_comp = {"score": trend_score(views), "evidence": f"last 14 days avg {sum(views[-14:]) / 14:.0f}/day vs prior {sum(views[:-14]) / max(len(views) - 14, 1):.0f}/day", "measured": True}
                rel_comp = {"score": clamp(lengths.get(article, 0) / 1000) if kind != "rss" else 70.0,
                            "evidence": f"article length {lengths.get(article, 0):,} bytes" if kind != "rss" else "curated publisher feed", "measured": kind != "rss"}
            comps = {
                "demand": demand_comp,
                "trend": trend_comp,
                "competition": competition(c, title),
                "monetization": {"score": float(strat.get("monetization", 50)), "evidence": "channel-level estimate from Phase 1 desk research", "measured": False},
                "evergreen": {"score": 80.0 if kind == "wikipedia" else 40.0, "evidence": "encyclopedic subject" if kind == "wikipedia" else "news item", "measured": False},
                "originality": {"score": round(100 * (1 - sim), 1), "evidence": f"max similarity to existing topics {sim:.2f}", "measured": True},
                "feasibility": {"score": 70.0, "evidence": "default for explainer format", "measured": False},
                "reliability": rel_comp,
            }
            score = total(comps, cfg["weights"])
            if kind in ("youtube", "rss"):   # something moving right now goes ahead of an evergreen of equal merit
                score = round(clamp(score + cfg.get("trending_bonus", 8)), 2)
            cls = classify(score, cfg["thresholds"])
            st = {"reject": "archived", "research_further": "research"}.get(cls, "candidate")  # never auto-approve
            bd_obj = {"class": cls, "components": comps, "source": kind, "article": article, "trending_video": trending}
            if direct_news or (kind == "rss" and summary):
                bd_obj.update({"direct_news": direct_news, "news_url": src, "news_summary": summary,
                               "published_at": pub.isoformat() if pub else None})
            tid = c.execute(
                "INSERT INTO topics (channel_id, title, normalized, status, score, score_breakdown) VALUES (%s,%s,%s,%s,%s,%s) "
                "ON CONFLICT (channel_id, normalized) DO NOTHING RETURNING id",
                (ch_id, title, n, st, score, Jsonb(bd_obj))).fetchone()
            if not tid:
                stats["duplicates"] += 1
                return
            urls = [(src, pub)] + ([(f"https://en.wikipedia.org/wiki/{urllib.parse.quote(article.replace(' ', '_'))}", None)] if kind == "rss" and article else [])
            for u, p in urls:
                sid = c.execute("INSERT INTO sources (url, published_at, publisher) VALUES (%s,%s,%s) ON CONFLICT (url) DO UPDATE SET retrieved_at=now() RETURNING id",
                                (u, p, urllib.parse.urlparse(u).netloc)).fetchone()[0]
                c.execute("INSERT INTO topic_sources VALUES (%s,%s) ON CONFLICT DO NOTHING", (tid[0], sid))
            c.commit()  # keep progress if a later request fails
            stats["inserted"] += 1
            stats["by_class"][cls] = stats["by_class"].get(cls, 0) + 1
