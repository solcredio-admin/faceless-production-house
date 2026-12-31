"""Production stages: start_production -> script (fact sheet + LLM + script QA) -> storyboard.

Each stage moves productions.status forward; the feeder queues the next stage from that status.
Files live under /work/projects/YYYY/MM/<production_id>/, rows in `artifacts` hold path + sha256.
"""
import hashlib, json, os, random, re, socket, urllib.parse, urllib.request
from datetime import date
from html.parser import HTMLParser
from pathlib import Path

import psycopg
from psycopg.types.json import Jsonb

import formulas
import learning
import style_registry
import llm
from research import fetch, wiki, norm

WORK = Path(os.environ.get("WORK_DIR", "/work"))
NUM = re.compile(r"\d+(?:[.,]\d+)*")
# the story must be told, not announced (owner feedback: weak hook, slow opening)
META = re.compile(r"\byou(?:'ll|\u2019ll|'d|\u2019d| will| would) (?:learn|see|discover|find out|know)\b|\btoday,? we\b|\bin this (?:video|short|clip)\b|\blet me (?:tell|show) you\b", re.I)
HOOK_CAP = 12   # words, about 4 s spoken. Learned QA profiles may go lower, never higher.


def db():
    return psycopg.connect(os.environ["DATABASE_URL"])


def save_artifact(c, pid, kind, rel, data, meta=None):
    """Write a new version of an artifact file and record it."""
    root = Path(c.execute("SELECT storage_path FROM productions WHERE id=%s", (pid,)).fetchone()[0])
    v = c.execute("SELECT coalesce(max(version),0)+1 FROM artifacts WHERE production_id=%s AND kind=%s", (pid, kind)).fetchone()[0]
    path = root / rel.format(v=v)
    path.parent.mkdir(parents=True, exist_ok=True)
    raw = data if isinstance(data, bytes) else (json.dumps(data, indent=2, ensure_ascii=False) if isinstance(data, (dict, list)) else data).encode()
    path.write_bytes(raw)
    c.execute("INSERT INTO artifacts (production_id, kind, version, path, sha256, meta) VALUES (%s,%s,%s,%s,%s,%s)",
              (pid, kind, v, str(path), hashlib.sha256(raw).hexdigest(), Jsonb(meta or {})))
    return path, v


def latest(c, pid, kind):
    r = c.execute("SELECT path, meta FROM artifacts WHERE production_id=%s AND kind=%s ORDER BY version DESC LIMIT 1", (pid, kind)).fetchone()
    if not r:
        raise RuntimeError(f"{pid}: no {kind} artifact yet")
    return Path(r[0]), r[1]


def style_for(c, pid):
    """The production's own style arm, else the channel's setting, else the default."""
    return c.execute("SELECT coalesce(p.style, ch.strategy->>'style', 'vox-explainer') FROM productions p "
                     "JOIN channels ch ON ch.id=p.channel_id WHERE p.id=%s", (pid,)).fetchone()[0]


# Blender videos allowed in flight at once while Mac is online (higher throughput when Mac connector is on).
MAC_BLENDER_BACKLOG = int(os.environ.get("MAC_BLENDER_BACKLOG", "6"))


# SQL on productions p: a Short of a two-voice channel (Ask Agy) while videos are drawn in Blender.
TALK = ("(p.source='auto' AND p.format<>'long-16x9' AND EXISTS (SELECT 1 FROM channels tc, settings ts WHERE tc.id=p.channel_id "
        "AND (tc.strategy->>'dialogue')::boolean AND ts.key='render' AND ts.value->>'visuals'='blender'))")


def draws_with_blender(c, pid):
    """Blender or stock for this production. Decided once, when first asked (the assets stage), then kept.
    Blender while render.visuals is 'blender', the production has a style, the Mac renderer is on and was heard
    from in the last 5 minutes, and fewer than MAC_BLENDER_BACKLOG Blender videos are waiting for it
    (channels with lock_style=true like CH06 Ask Agy get extra priority headroom).
    A two-voice conversation is always Blender: its characters only exist there, so it waits for the Mac instead."""
    kept, talk = c.execute("SELECT p.visuals, " + TALK + " FROM productions p WHERE p.id=%s", (pid,)).fetchone()
    if kept:
        return kept == "blender"
    if talk:
        c.execute("UPDATE productions SET visuals='blender' WHERE id=%s", (pid,))
        return True
    host = os.environ.get("WORKER_HOST", socket.gethostname())
    blender = c.execute(
        "SELECT s.value->>'visuals' = 'blender' AND coalesce(p.style, ch.strategy->>'style') IS NOT NULL "
        "AND coalesce((SELECT value->>'enabled' FROM settings WHERE key='mac_render'), 'true') = 'true' "
        "AND EXISTS (SELECT 1 FROM workers w WHERE w.host<>%s AND 'render' = ANY(string_to_array(w.kind, '+')) AND w.heartbeat_at > now() - interval '5 minutes') "
        "AND (SELECT count(*) FROM productions q WHERE q.visuals='blender' AND q.status IN ('assets','animating','rendering')) < "
        "    (%s + CASE WHEN coalesce((ch.strategy->>'lock_style')::boolean, false) THEN 3 ELSE 0 END) "
        "FROM settings s, productions p JOIN channels ch ON ch.id=p.channel_id WHERE s.key='render' AND p.id=%s",
        (host, MAC_BLENDER_BACKLOG, pid)).fetchone()[0] is True
    c.execute("UPDATE productions SET visuals=%s WHERE id=%s", ("blender" if blender else "stock", pid))
    return blender


def set_status(c, pid, status, detail=None):
    c.execute("UPDATE productions SET status=%s, updated_at=now() WHERE id=%s", (status, pid))
    c.execute("INSERT INTO events (actor, entity, entity_id, action, detail) VALUES ('pipeline','production',%s,%s,%s)",
              (pid, status, Jsonb(detail) if detail else None))


# ---------- start ----------

def start_production(payload):
    with db() as c:
        cfg = c.execute("SELECT value FROM settings WHERE key='content'").fetchone()[0]
        long = payload.get("format") == "long-16x9"
        if long and not payload.get("topic_id"):
            import longform  # imports this module, so not at the top
            row = longform.proven_topic(c, payload["channel_id"], cfg)
        elif payload.get("topic_id"):
            row = c.execute("SELECT id, channel_id, formula_id FROM topics WHERE id=%s", (payload["topic_id"],)).fetchone()
        else:
            penalty = c.execute("SELECT (value->>'topic_penalty')::numeric FROM settings WHERE key='feedback'").fetchone()[0]
            row = c.execute(
                "SELECT t.id, t.channel_id, t.formula_id FROM topics t WHERE t.channel_id=%s AND t.status IN ('candidate','research','approved') "
                "AND (t.qa->>'passed')::boolean AND (t.status='approved' OR (NOT %s AND t.score >= %s)) AND t.id NOT IN (SELECT topic_id FROM productions) "
                f"ORDER BY (t.status='approved') DESC, {learning.TOPIC_ORDER_SQL} DESC LIMIT 1",  # the owner's picks go first
                (payload["channel_id"], bool(cfg.get("require_topic_approval")), cfg["min_topic_score"], penalty)).fetchone()
        if not row:
            return {"started": None, "reason": "no eligible topic"}
        tid, ch, topic_formula = row[0], row[1], (row[2] if len(row) > 2 else None)
        today = date.today()
        pid = f"P-{today:%Y-%m}-{c.execute('SELECT nextval(%s)', ('production_seq',)).fetchone()[0]:04d}"
        path = WORK / "projects" / f"{today:%Y}" / f"{today:%m}" / pid
        strat = c.execute("SELECT strategy FROM channels WHERE id=%s", (ch,)).fetchone()[0]
        personas = [p["id"] for p in strat.get("personas", [])] or ["default"]
        speeds = [float(x) for x in strat.get("voice_speeds", [1.0])]
        pick = lambda col, opts: learning.choose(opts, learning.arm_stats(c, ch, col))  # each channel learns its own arms
        style = strat.get("style")
        template = pick("template", cfg["templates"])
        hook_type = pick("hook_type", cfg["hooks"])
        formula_id = None
        if cfg.get("style_arms") and not strat.get("lock_style"):  # every registered style competes unless channel locks its unified look
            style = pick("style", strat.get("styles") or style_registry.find())
        if cfg.get("formula_arms", True):
            active_f = formulas.active_formulas(c)
            if long:  # an episode keeps the formula its Short won with
                active_f = [f for f in active_f if f["id"] == topic_formula] or active_f
            if active_f:
                f_stats = dict(learning.arm_stats(c, ch, "formula_id"))
                if topic_formula and any(f["id"] == topic_formula for f in active_f):
                    w, l = f_stats.get(topic_formula, (0, 0))
                    f_stats[topic_formula] = (w + 1.0, l)  # bias toward the trend-matched formula while keeping bandit exploration
                formula_id = learning.choose([f["id"] for f in active_f], f_stats)
                chosen = next((f for f in active_f if f["id"] == formula_id), None)
                if chosen:
                    bundle = formulas.resolve_bundle(chosen, cfg, strat, available_styles=style_registry.find())
                    template, hook_type = bundle["template"], bundle["hook_type"]
                    if bundle["style"]:
                        style = bundle["style"]
        if long:  # an episode is not written to a template or hook type, so its results must not count for one
            template, hook_type = "episode", None
        c.execute("INSERT INTO productions (id, channel_id, topic_id, format, template, hook_type, persona, voice_speed, status, storage_path, style, formula_id) "
                  "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,'scripting',%s,%s,%s)",
                  (pid, ch, tid, "long-16x9" if long else "short-9x16", template, hook_type,
                   pick("persona", personas), pick("voice_speed", speeds), str(path), style, formula_id))
        c.execute("UPDATE topics SET status='used' WHERE id=%s", (tid,))
        set_status(c, pid, "scripting", {"topic_id": tid, "formula_id": formula_id})
        return {"started": pid, "topic_id": tid, "formula_id": formula_id}


# ---------- script ----------

ABBREV_END = re.compile(r"(?:^|\s)(?:(?:[A-Za-z]\.)+|(?:Mr|Mrs|Ms|Dr|Prof|St|Jr|Sr|vs|etc|Inc|Ltd|No)\.)[\"')\u201d]*$")


def split_sentences(text):
    """Split narration/source text into sentences without breaking initials or titles ('John J. Ray III', 'Dr. Price')."""
    raw = re.split(r"(?<=[.!?])\s+|(?<=[.!?][\"'\u201d)])\s+", text.strip())
    out = []
    for part in raw:
        part = part.strip()
        if not part:
            continue
        if out and ABBREV_END.search(out[-1]):
            out[-1] = f"{out[-1]} {part}"
        else:
            out.append(part)
    return out


def sentences(text):
    return [s for s in split_sentences(text) if 20 <= len(s) <= 400]


# Publishers whose pages may back up Wikipedia or supply direct AI news facts.
SECOND_SOURCES = ("britannica.com", "nationalgeographic.com", "smithsonianmag.com", "history.com", "gov", "edu")
NEWS_SOURCES = (
    "technologyreview.com", "arstechnica.com", "techcrunch.com", "theverge.com",
    "venturebeat.com", "wired.com", "openai.com", "anthropic.com", "blog.google", "deepmind.google",
    "arxiv.org", "nature.com", "science.org", "sciencedaily.com", "scientificamerican.com",
    "quantamagazine.org", "reuters.com", "apnews.com", "bbc.com", "bbc.co.uk", "npr.org", "pbs.org",
)


def trusted(url, allow=SECOND_SOURCES):
    u = urllib.parse.urlparse(url)
    host = u.hostname or ""
    return u.scheme == "https" and not u.path.lower().endswith(".pdf") and any(host == d or host.endswith("." + d) for d in allow)


class TrustedRedirects(urllib.request.HTTPRedirectHandler):
    """A redirect is refused before it is requested, not after: it could point inside our network."""
    allow = SECOND_SOURCES

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return super().redirect_request(req, fp, code, msg, headers, newurl) if trusted(newurl, self.allow) else None


class NewsRedirects(TrustedRedirects):
    allow = NEWS_SOURCES + SECOND_SOURCES


def _fetch_article_facts(url, limit=18):
    if not trusted(url, NEWS_SOURCES + SECOND_SOURCES):
        return []
    try:
        with urllib.request.build_opener(NewsRedirects).open(
            urllib.request.Request(url, headers={"User-Agent": "FPHouse-research/1.0"}), timeout=12
        ) as r:
            if "html" not in r.headers.get("Content-Type", ""):
                return []
            page = Paragraphs()
            page.feed(r.read(600_000).decode("utf-8", "replace"))
    except Exception:
        return []
    return [s for p in page.out for s in sentences(" ".join(p.split()))][:limit]


def fact_sheet(title, article, bd=None):
    """Facts come only from sources we fetched, never from the model's memory.
    Supports Wikipedia subjects, direct curated AI news items, and multi-source Trend Radar topics."""
    bd = bd or {}
    if bd.get("source") == "trend_radar" and not article:
        urls = [u for u in (bd.get("trusted_sources") or []) if trusted(u, NEWS_SOURCES + SECOND_SOURCES)]
        summary_facts = sentences(bd.get("trend_summary") or "")
        if not summary_facts and (bd.get("trend_summary") or "").strip():
            summary_facts = [(bd.get("trend_summary") or "").strip()[:400]]
        primary_facts = _fetch_article_facts(urls[0], limit=20) if urls else []
        second_facts = _fetch_article_facts(urls[1], limit=14) if len(urls) >= 2 else []
        facts = list(dict.fromkeys(summary_facts + primary_facts + second_facts))[:40]
        if len(facts) < 3:
            raise RuntimeError(f"not enough trusted trend source material for {title!r} ({len(facts)} sentences)")
        return {
            "topic": title,
            "article": title,
            "source_url": urls[0] if urls else "https://trends.google.com/",
            "second_url": urls[1] if len(urls) >= 2 else None,
            "second_count": len(second_facts),
            "facts": facts,
            "numbers": sorted({n.replace(",", "") for f in facts for n in NUM.findall(f)}),
        }
    if bd.get("direct_news"):
        news_url = bd.get("news_url") or ""
        summary_facts = sentences(bd.get("news_summary") or "")
        if not summary_facts and (bd.get("news_summary") or "").strip():
            summary_facts = [(bd.get("news_summary") or "").strip()[:400]]
        article_facts = _fetch_article_facts(news_url) if news_url else []
        facts = list(dict.fromkeys(summary_facts + article_facts))
        second_url, extra = None, []
        if article:
            d = wiki({"action": "query", "prop": "extracts", "explaintext": 1, "exsectionformat": "plain", "titles": article})
            pages = d.get("query", {}).get("pages", [])
            extra = sentences(((pages[0].get("extract") or "") if pages else "")[:4000])[:10]
            if extra:
                second_url = f"https://en.wikipedia.org/wiki/{article.replace(' ', '_')}"
        if len(facts) + len(extra) < 3:
            # Ground the psychological context in a verified Wikipedia article on automation/AI psychology when a feed blocks scraping.
            d = wiki({"action": "query", "prop": "extracts", "explaintext": 1, "exsectionformat": "plain", "titles": "Automation bias"})
            pages = d.get("query", {}).get("pages", [])
            extra += sentences(((pages[0].get("extract") or "") if pages else "")[:3000])[:8]
            second_url = second_url or "https://en.wikipedia.org/wiki/Automation_bias"
        facts = (facts + extra)[:40]
        if len(facts) < 3:
            raise RuntimeError(f"not enough news source material for {title!r} ({len(facts)} sentences)")
        return {"topic": title, "article": article or title, "source_url": news_url or second_url, "second_url": second_url,
                "second_count": len(extra), "facts": facts,
                "numbers": sorted({n.replace(",", "") for f in facts for n in NUM.findall(f)})}

    d = wiki({"action": "query", "prop": "extracts", "explaintext": 1, "exsectionformat": "plain", "titles": article})
    pages = d.get("query", {}).get("pages", [])
    text = (pages[0].get("extract") or "") if pages else ""
    facts = sentences(text[:8000])[:40]
    if len(facts) < 5:
        raise RuntimeError(f"not enough source material for {article!r} ({len(facts)} sentences)")
    url = f"https://en.wikipedia.org/wiki/{article.replace(' ', '_')}"
    second_url, more = second_source(title, article)
    facts += more
    return {"topic": title, "article": article, "source_url": url, "second_url": second_url, "second_count": len(more), "facts": facts,
            "numbers": sorted({n.replace(",", "") for f in facts for n in NUM.findall(f)})}


class Paragraphs(HTMLParser):
    def __init__(self):
        super().__init__()
        self.depth, self.out, self.in_title, self.title = 0, [], False, ""

    def handle_starttag(self, tag, attrs):
        if tag == "p":
            self.depth, self.out = 1, self.out + [""]
        self.in_title = self.in_title or tag == "title"

    def handle_endtag(self, tag):
        if tag == "p":
            self.depth = 0
        elif tag == "title":
            self.in_title = False

    def handle_data(self, data):
        if self.in_title:
            self.title += data
        if self.depth:
            self.out[-1] += data


def about(text, title):
    """text names the whole subject (so a page on Apollo 11 does not back up Apollo 13)."""
    return set(norm(title).split()) <= set(norm(text).split())


def second_source(title, article):
    """(url, facts) from one trusted page the article cites, or (None, []). Never fails the script stage."""
    try:
        d = wiki({"action": "query", "prop": "extlinks", "titles": article, "ellimit": 500})
        links = [x.get("url", "") for x in d["query"]["pages"][0].get("extlinks", [])]
    except Exception:
        return None, []
    for url in [u for u in links if trusted(u)][:4]:
        try:
            with urllib.request.build_opener(TrustedRedirects).open(urllib.request.Request(url, headers={"User-Agent": "FPHouse-research/0.1"}), timeout=10) as r:
                if "html" not in r.headers.get("Content-Type", ""):
                    continue
                page = Paragraphs()
                page.feed(r.read(600_000).decode("utf-8", "replace"))
        except Exception:
            continue
        if not about(page.title, title):
            continue
        facts = [s for p in page.out for s in sentences(" ".join(p.split()))][:10]
        if len(facts) >= 3:
            return url, facts
    return None, []


def clean_script(text):
    """Small models add headings, timestamps and preambles; strip them deterministically."""
    lines = []
    for ln in text.strip().splitlines():
        ln = re.sub(r"\*\*?\(?\d+\s*[-–]\s*\d+\s*s(ec(ond)?s?)?\)?:?\*?\*?", "", ln)   # (0-5 seconds)
        ln = re.sub(r"^\s*(#+|\*\*[^*]+\*\*:?|\[[^\]]+\]|(hook|context|closing|main idea|explanation|cta)\s*:)\s*", "", ln, flags=re.I)
        ln = ln.replace("**", "").replace("*", "").strip()
        if ln:
            lines.append(ln)
    if lines and re.match(r"^(okay|ok|sure|here'?s|here is)\b", lines[0], re.I) and lines[0].rstrip().endswith(":"):
        lines = lines[1:]
    text = " ".join(lines).strip()
    # Owner rule: no em/en dashes anywhere (subtitles, hook text). A comma keeps the spoken pause.
    text = re.sub(r"\s*[\u2014\u2013]\s*", ", ", text)
    return re.sub(r",\s*([,.!?])", r"\1", text)


def specificity(script):
    """Concrete names and numbers per 100 words (capitalized words not starting a sentence, or containing a digit)."""
    words = script.split()
    starts = {0} | {i + 1 for i, w in enumerate(words) if re.search(r"[.!?][\"')\u201d]*$", w)}
    n = sum(1 for i, w in enumerate(words) if re.search(r"\d", w) or (i not in starts and w[:1].isupper()))
    return round(n / max(len(words), 1) * 100, 1)


def generation_targets(cfg, profile=None):
    """Apply the channel's learned quality profile to both generation and QA."""
    prof = {"min_words": cfg["short"]["min_words"], "max_words": cfg["short"]["max_words"], "max_hook_words": HOOK_CAP, "min_specificity": 0, **(profile or {})}
    prof["max_hook_words"] = min(prof["max_hook_words"], HOOK_CAP)
    target_words = min(max(cfg["short"]["target_words"], prof["min_words"]), prof["max_words"])
    return prof, target_words


# Sexual, self-harm and gore wording or slurs that a channel must never post by itself. Only words that are unsafe in any
# story: "kill", "drug" or "torture" are ordinary in history and science. `sex` alone is left to the topic check.
# shortcut: a word list misses polite paraphrases, add a model check if one gets through.
EXPLICIT = re.compile(
    r"\b(porn\w*|nudes?|nudity|nudif\w*|naked(?!\s+(?:eye|mole|short|singularit))|undress\w*|lingerie|pubic|genital\w*|penis\w*|vagina\w*"
    r"|orgasm\w*|erotic\w*|fetish\w*|masturbat\w*|onlyfans|incest\w*|p(?:a)?edophil\w*|molest\w*|rap(?:ed|ist|ists)"
    r"|(?:having|have|had) sex|sex (?:acts?|tapes?|toys?|scenes?|videos?)|sexual(?:ly)? (?:explicit|acts?|assault\w*|abuse\w*|content|images?)"
    r"|explicit (?:footage|images?|photos?|videos?|content|scenes?)"
    r"|strip\w* (?:naked|(?:my|your|him|her|them)sel(?:f|ves)|(?:my|your|his|her|their) (?:selfies?|photos?|clothes))"
    r"|suicid\w*|self-harm\w*|kill(?:ed|ing)? (?:my|your|him|her|them)sel(?:f|ves)|dismember\w*|disembowel\w*|gory"
    r"|\w*fuck\w*|\w*shit|shitty|cunts?|nigg(?:er|a)s?|faggots?)\b", re.I)


def explicit(text):
    """The explicit words in a text, lower case, in order. Pure."""
    return list(dict.fromkeys(m.group(0).lower() for m in EXPLICIT.finditer(text or "")))


def script_qa(script, sheet, cfg, max_similarity_found, profile=None):
    prof, _ = generation_targets(cfg, profile)
    words = script.split()
    nums_in_script = {n.replace(",", "") for n in NUM.findall(script)}
    first = re.split(r"(?<=[.!?])\s", script, maxsplit=1)[0]
    checks = {
        "length": prof["min_words"] <= len(words) <= prof["max_words"],
        "numbers_traceable": nums_in_script <= set(sheet["numbers"]),
        "no_markup": not re.search(r"[#*\[\]]|\b\d+\s*-\s*\d+\s*seconds?\b", script, re.I),
        "no_banned_phrases": not any(p in script.lower() for p in cfg["banned_phrases"]),
        "no_meta_narration": not META.search(script),
        "not_explicit": not explicit(script),
        "short_hook": len(first.split()) <= prof["max_hook_words"],
        "specific": specificity(script) >= prof["min_specificity"],
        "not_repetitive": max_similarity_found < cfg["max_script_similarity"],
    }
    return all(checks.values()), checks, sorted(nums_in_script - set(sheet["numbers"]))


HOOKS = {
    "question": "Open with a short, genuinely intriguing question.",
    "surprising_fact": "Open with the single most surprising fact from the fact sheet.",
    "myth_vs_reality": "Open by naming a common assumption, then show what the facts say instead.",
    "imagine": "Open with one vivid 'imagine...' sentence that puts the viewer in the scene.",
    "countdown": "Open by promising three things the viewer will learn, then deliver them in order.",
}
TEMPLATES = {
    "explainer": "Explain what it is and why it matters.",
    "story": "Tell it as a story with a clear beginning, turning point and outcome.",
    "how_it_works": "Walk through how it works, step by step, with one everyday analogy.",
    "what_if": "Frame it around one 'what if' that the facts can actually answer.",
}


# How this particular video looks at its subject; rotated so a channel does not repeat itself.
ANGLES = {
    "cause": "Build the story around why it happened.",
    "consequence": "Build the story around what it changed.",
    "one_detail": "Follow one concrete detail and use it to explain the rest.",
    "misconception": "Set what people tend to assume against what the facts show.",
    "mechanism": "Explain the one mechanism that makes it work.",
}


def pick_hook(reply, sheet, cfg, cap):
    """The best opening line out of the model's candidates, or None. Pure, unit-tested."""
    good = []
    for line in reply.splitlines():
        h = clean_script(re.sub(r"^\s*(\d+[.)]|[-*])\s*", "", line)).strip().strip('"').strip()
        if h and h[-1] not in ".?!":
            h += "."
        n = len(h.split())
        if (4 <= n <= cap and not META.search(h) and not any(p in h.lower() for p in cfg["banned_phrases"])
                and {x.replace(",", "") for x in NUM.findall(h)} <= set(sheet["numbers"]) and len(re.findall(r"[.?!](\s|$)", h)) == 1):
            good.append(h)
    # concrete beats vague (names, numbers), then shorter
    return max(good, key=lambda h: (min(specificity(h), 40), -len(h.split())), default=None)


def with_hook(script_text, hook_line):
    """Make the chosen line the opening sentence, replacing whatever the model opened with."""
    if not hook_line or script_text.startswith(hook_line):
        return script_text
    rest = re.split(r"(?<=[.!?])\s+", script_text, maxsplit=1)
    return f"{hook_line} {rest[1]}" if len(rest) > 1 else script_text


def parse_dialogue(raw, partner_name="Agy"):
    """Parse 'HOST: ...' / 'AGY: ...' lines into clean spoken text and speaker-tagged turns. Pure, unit-tested."""
    partner_pat = re.escape(partner_name)
    label_re = re.compile(rf"^\s*\*?\*?(HOST|HUMAN|SPEAKER\s*A|A|{partner_pat}|AI|SPEAKER\s*B|B)\*?\*?\s*:\s*(.+)$", re.I)
    turns = []
    for ln in (raw or "").strip().splitlines():
        m = label_re.match(ln.strip())
        if not m:
            continue
        who = m.group(1).upper().replace(" ", "")
        spk = "A" if who in ("HOST", "HUMAN", "SPEAKERA", "A") else "B"
        txt = clean_script(m.group(2))
        if not txt:
            continue
        if turns and turns[-1]["speaker"] == spk:
            turns[-1]["text"] = f"{turns[-1]['text']} {txt}"
        else:
            turns.append({"speaker": spk, "name": "Host" if spk == "A" else partner_name, "text": txt})
    full = " ".join(t["text"] for t in turns).strip()
    return full, turns


def dialogue_ok(turns, partner_name="Agy"):
    """Require genuine back-and-forth conversation between Host (A) and partner (B), addressing partner by name."""
    if len(turns) < 4:
        return False
    speakers = {t["speaker"] for t in turns}
    full = " ".join(t["text"] for t in turns).lower()
    return speakers == {"A", "B"} and partner_name.lower() in full


def local_model(c):
    return c.execute("SELECT value->'writer'->>'model' FROM settings WHERE key='llm'").fetchone()[0]


def structured_fits(c, role):
    """The local 4B writer never passes the structured format's length check, so without the CLI bridge it writes plain narration."""
    return role != "writer" or bool((os.environ.get("CLI_BRIDGE_URL") or "").strip() and llm.cli_subs_enabled(c))


def script(payload):
    pid = payload["production_id"]
    with db() as c:
        cfg = c.execute("SELECT value FROM settings WHERE key='content'").fetchone()[0]
        ch, title, bd, template, hook, status, persona_id, strat, formula_id, fmt, parent = c.execute(
            "SELECT p.channel_id, t.title, t.score_breakdown, p.template, p.hook_type, p.status, p.persona, ch.strategy, p.formula_id, p.format, p.parent_id FROM productions p "
            "JOIN topics t ON t.id=p.topic_id JOIN channels ch ON ch.id=p.channel_id WHERE p.id=%s", (pid,)).fetchone()
        persona = next((x for x in strat.get("personas", []) if x["id"] == persona_id), None)
        formula = formulas.get_formula(c, formula_id) if formula_id else None
        if status != "scripting":
            return {"skipped": f"status is {status}"}
        if parent:
            import clips  # a Short cut from an episode has no script of its own
            return clips.cut(c, pid, may_move=True)
        long = fmt == "long-16x9"
        article = (bd or {}).get("article") or title
        sheet = fact_sheet(title, article, bd=bd)
        save_artifact(c, pid, "factsheet", "script/factsheet-v{v}.json", sheet)
        c.execute("DELETE FROM claims WHERE production_id=%s", (pid,))
        src_pub = urllib.parse.urlparse(sheet["source_url"]).netloc or "en.wikipedia.org"
        src = c.execute("INSERT INTO sources (url, publisher) VALUES (%s,%s) ON CONFLICT (url) DO UPDATE SET retrieved_at=now() RETURNING id", (sheet["source_url"], src_pub)).fetchone()[0]
        second = sheet.get("second_url")
        src2 = c.execute("INSERT INTO sources (url, publisher) VALUES (%s,%s) ON CONFLICT (url) DO UPDATE SET retrieved_at=now() RETURNING id",
                         (second, urllib.parse.urlparse(second).netloc)).fetchone()[0] if second else None
        for i, f in enumerate(sheet["facts"]):
            if NUM.search(f):  # numeric claims get a ledger row; shown to the reviewer as single-source
                c.execute("INSERT INTO claims (topic_id, production_id, text, status, source_ids) SELECT topic_id, id, %s, 'unverified', %s FROM productions WHERE id=%s",
                          (f, [src2 if i >= len(sheet["facts"]) - sheet.get("second_count", 0) else src], pid))
        c.commit()

        facts = "\n".join(f"- {f}" for f in sheet["facts"])
        guidance = learning.channel_lessons(c, ch)
        if formula:
            guidance = formulas.formula_prompt_block(formula) + guidance
        quality_profile, target_words = generation_targets(cfg, strat.get("qa"))
        rev = c.execute("SELECT notes, reasons FROM feedback WHERE production_id=%s AND decision='revise' ORDER BY created_at DESC LIMIT 1", (pid,)).fetchone()
        if rev:
            guidance = [f'Revision request for this video: "{rev[0] or ", ".join(rev[1])}"'] + guidance
        lessons_txt = ("\nLessons from the reviewer (apply them):\n" + "\n".join(f"- {g}" for g in guidance)) if guidance else ""
        def similarity(text):
            return c.execute("SELECT coalesce(max(similarity(%s, a.meta->>'text')), 0) FROM artifacts a JOIN productions p ON p.id=a.production_id "
                             "WHERE a.kind='script' AND p.channel_id=%s AND p.id<>%s", (text, ch, pid)).fetchone()[0]

        def accept(text, checks, attempts, **extra):
            save_artifact(c, pid, "script", "script/script-v{v}.txt", text,
                          {"text": text, "words": len(text.split()), "hook": hook, "template": template, "qa": checks,
                           "attempts": attempts, "lessons_applied": guidance, "persona": persona_id, **extra})
            set_status(c, pid, "storyboard", {"attempts": len(attempts)})
            return {"production_id": pid, "words": len(text.split()), "attempts": len(attempts)}

        if long:
            import longform
            text, chapters, checks, n = longform.write(c, pid, sheet, cfg, quality_profile, persona, guidance, strat.get("angle", ""))
            return accept(text, checks, [{"attempt": n, "checks": checks, "words": len(text.split())}], chapters=chapters)
        feedback, attempts = "", []
        audience = learning.retention_lessons(c, ch)
        dialogue_mode = bool(strat.get("dialogue"))
        partner_name = strat.get("partner_name") or "Agy"
        role = cfg.get("script_llm", "writer")
        revising = cfg.get("script_revision") and not dialogue_mode and structured_fits(c, role)
        if revising:
            import script_revision  # imports this module, so not at the top
            ok, attempts = script_revision.generate(
                c, sheet, persona, style_for(c, pid), cfg, quality_profile, target_words,
                role=role, attempts=cfg["script_attempts"], lessons=guidance,
                similarity=similarity, production_id=pid, angle_hint=strat.get("angle", ""), audience=audience)
            if ok:
                last = attempts[-1]
                return accept(last["script"], last["checks"], attempts, parts=last["parts"], claims=last["claims"])
            c.commit()
            revising = attempts[-1]["model"] != local_model(c)  # subscriptions ran out: the local model gets the plain format
        used_angles = {r[0] for r in c.execute("SELECT a.meta->>'angle' FROM artifacts a JOIN productions p ON p.id=a.production_id "
                                              "WHERE a.kind='script' AND p.channel_id=%s ORDER BY a.created_at DESC LIMIT 2", (ch,))}
        angle = random.choice([a for a in ANGLES if a not in used_angles])
        first_line = None
        if not revising and not dialogue_mode:
            reply, _ = llm.complete(c, "writer", [
                {"role": "system", "content": "You write opening lines that stop people scrolling past short educational videos."},
                {"role": "user", "content": f"FACT SHEET about \"{sheet['topic']}\":\n{facts}\n\nWrite 5 different opening lines, one per line, numbered. "
                 f"Each is one sentence of 4 to {quality_profile['max_hook_words']} words that opens a concrete curiosity gap or surprise. {HOOKS[hook]} Use only facts from the sheet. "
                 "Never announce the video. No em dashes or en dashes." + "".join(f"\n{x}" for x in audience)}],
                max_tokens=200, production_id=pid, task="hooks", temperature=0.9)
            first_line = pick_hook(reply, sheet, cfg, quality_profile["max_hook_words"])
        for attempt in range(0 if revising else cfg["script_attempts"]):
            if dialogue_mode:
                prompt = (
                    f"FACT SHEET about \"{sheet['topic']}\" (source: {sheet['source_url']}):\n{facts}\n\n"
                    f"Write a punchy 60-second two-person conversation between HOST (curious human) and {partner_name.upper()} (an articulate AI companion explaining the topic), "
                    f"aiming for {target_words} spoken words total (between {quality_profile['min_words']} and {quality_profile['max_words']} words, excluding speaker labels).\n"
                    f"Format strictly as alternating lines starting with 'HOST:' or '{partner_name.upper()}:' (5 to 7 turns total).\n"
                    f"- Line 1 MUST be HOST asking or reacting directly to {partner_name} by name in at most {quality_profile['max_hook_words']} words (a sharp 3-second hook).\n"
                    f"- {partner_name.upper()} clearly explains what the leading AI tool or breakthrough does using concrete verified facts from the fact sheet (how it genuinely helps).\n"
                    f"- HOST pushes back or asks what the catch is (mid-video turn to hold retention).\n"
                    f"- {partner_name.upper()} injects the human psychology angle: the cognitive habit, emotional dependency, automation bias, or quiet unease hidden beneath that convenience, ending on one sharp memorable closing line.\n"
                    f"Structure: {TEMPLATES[template]}\nAngle: {ANGLES[angle]}\n"
                    + (f"This channel's point of view: {strat['angle']}\n" if strat.get("angle") else "")
                    + f"Include at least {quality_profile['min_specificity']} concrete-detail points per 100 words using ONLY names and numbers from the fact sheet. "
                    "Plain spoken English. No timestamps, emojis, stage directions, markdown, or em/en dashes. Never describe the video."
                    + "".join(f"\n{x}" for x in audience) + lessons_txt + feedback
                )
                system = f"You write gripping, educational two-voice AI & psychology dialogues between a human Host and an AI explainer named {partner_name}."
            else:
                prompt = (f"FACT SHEET about \"{sheet['topic']}\" (source: {sheet['source_url']}):\n{facts}\n\n"
                          f"Write narration for a 60-second vertical edutainment video, aim for {target_words} words "
                          f"(between {quality_profile['min_words']} and {quality_profile['max_words']}). "
                          f"Keep the first sentence to at most {quality_profile['max_hook_words']} words. "
                          f"Include at least {quality_profile['min_specificity']} concrete-detail points per 100 words, "
                          "using only names and numbers supported by the fact sheet.\n"
                          + (f"Begin with exactly this sentence: \"{first_line}\"\n" if first_line else f"Hook: {HOOKS[hook]}\n")
                          + f"Structure: {TEMPLATES[template]}\nAngle: {ANGLES[angle]}\n"
                          + (f"This channel's point of view: {strat['angle']}\n" if strat.get("angle") else "") +
                          "Edutainment craft: after the hook, include a mid-story turn or contrast that holds attention, teach one clear mechanism, cause, or mental model (not a dry list of trivia), and end with one sharp takeaway that ties back to the hook.\n"
                          "Rules: use ONLY facts from the fact sheet. Do not add any number, date or name that is not in it. "
                          "Plain spoken English. No headings, labels, timestamps, emojis or stage directions. "
                          "Tell the story itself: never describe the video or what the viewer will learn (no 'you'll learn', 'you'd see', 'today we'). "
                          "Never use em dashes or en dashes." + "".join(f"\n{x}" for x in audience) + lessons_txt + feedback)
                system = "You write gripping, accurate edutainment narration for short videos that both entertain and teach one clear concept."
            if persona:
                system += f" Your voice: {persona['style']}."
            raw_text, usage = llm.complete(c, "writer", [{"role": "system", "content": system}, {"role": "user", "content": prompt}],
                                           max_tokens=550 if dialogue_mode else 450, production_id=pid, task="script",
                                           prefer_cli=dialogue_mode or None,  # two-voice scripts have no structured format, so this is their only writer
                                           temperature=persona.get("temperature") if persona else None)
            turns = []
            if dialogue_mode:
                text, turns = parse_dialogue(raw_text, partner_name=partner_name)
                ok, checks, stray = script_qa(text, sheet, cfg, similarity(text), quality_profile)
                checks["dialogue"] = dialogue_ok(turns, partner_name=partner_name)
                ok = all(checks.values())
            else:
                text = with_hook(clean_script(raw_text), first_line)
                ok, checks, stray = script_qa(text, sheet, cfg, similarity(text), quality_profile)
            attempts.append({"attempt": attempt + 1, "checks": checks, "stray_numbers": stray, "words": len(text.split()),
                             "specificity": specificity(text), **usage})
            if ok:
                extra = {"angle": angle}
                if dialogue_mode:
                    extra.update({"turns": turns, "partner_name": partner_name})
                return accept(text, checks, attempts, **extra)
            failed = [k for k, v in checks.items() if not v]
            hints = {"not_explicit": "remove all sexual, graphic or self-harm wording; if the topic needs it, tell another part of the story",
                     "no_meta_narration": "stop describing what the viewer will learn; state the facts directly as a story",
                     "specific": "name more concrete facts (names, places, numbers) from the fact sheet",
                     "short_hook": f"make the first sentence at most {(strat.get('qa') or {}).get('max_hook_words', 25)} words",
                     "dialogue": f"use 5 to 7 alternating HOST: and {partner_name.upper()}: lines and address {partner_name} by name in line 1",
                     "length": "stay inside the word range"}
            feedback = f"\n\nYour previous draft failed these checks: {', '.join(hints.get(k, k) for k in failed)}."
            if stray:
                feedback += f" It used numbers not in the fact sheet: {', '.join(stray)}. Remove them."
            c.commit()  # keep ai_usage rows from failed attempts
        # A check that fails every attempt loosens this channel's QA taste right away (bounded, logged), so the
        # next try can pass; before, failed scripts never reached the calibration statistics.
        rates = {k: sum(1 for a in attempts if not a["checks"].get(k, True)) / len(attempts) for k in ("specific", "short_hook", "length")}
        before = strat.get("qa")
        after = learning.relax(before, rates) if before else None
        if after and after != before:
            c.execute("UPDATE channels SET strategy = jsonb_set(strategy, '{qa}', %s) WHERE id=%s", (Jsonb(after), ch))
            c.execute("INSERT INTO events (actor, entity, entity_id, action, detail) VALUES ('qa-calibrator','channel',%s,'qa_calibrated',%s)",
                      (ch, Jsonb({"before": before, "after": after, "source": f"script failures on {pid}", "fail_rates": rates})))
            c.commit()
        raise RuntimeError(f"script QA failed after {len(attempts)} attempts: {[a['checks'] for a in attempts][-1]}")


# ---------- storyboard (deterministic) ----------

def sentence_scenes(text, min_words):
    """One scene per sentence; very short sentences join the next one, a short last one joins the one before. Pure."""
    out, cur = [], []
    for s in split_sentences(text):
        cur.append(s)
        if len(" ".join(cur).split()) >= min_words:
            out.append(" ".join(cur)); cur = []
    if cur:
        if out and len(" ".join(cur).split()) < min_words:
            out[-1] += " " + " ".join(cur)
        else:
            out.append(" ".join(cur))
    return out


def storyboard(payload):
    pid = payload["production_id"]
    with db() as c:
        if c.execute("SELECT parent_id FROM productions WHERE id=%s", (pid,)).fetchone()[0]:
            import clips
            return clips.cut(c, pid)
        path, meta = latest(c, pid, "script")
        turns = (meta or {}).get("turns") or []
        chapters, chapter_of = (meta or {}).get("chapters") or [], []   # an episode: each scene knows its chapter
        scene_items = []  # [(text, speaker_or_None, speaker_name_or_None)]
        if turns:
            for turn in turns:
                sents = split_sentences(turn["text"])
                cur = []
                for s in sents:
                    cur.append(s)
                    if len(" ".join(cur).split()) >= 14:
                        scene_items.append((" ".join(cur), turn["speaker"], turn.get("name")))
                        cur = []
                if cur:
                    if scene_items and scene_items[-1][1] == turn["speaker"] and len(" ".join(cur).split()) < 7:
                        prev_t, prev_s, prev_n = scene_items[-1]
                        scene_items[-1] = (prev_t + " " + " ".join(cur), prev_s, prev_n)
                    else:
                        scene_items.append((" ".join(cur), turn["speaker"], turn.get("name")))
        elif chapters:
            for n, ch in enumerate(chapters):
                found = [(s, None, None) for s in sentence_scenes(ch["text"], 14)]
                scene_items += found
                chapter_of += [n] * len(found)
        else:
            # Owner feedback: footage must follow what is being said. One scene per sentence (very short ones merge
            # with the next), so each clip cuts in exactly when its sentence starts.
            scene_items = [(s, None, None) for s in sentence_scenes(path.read_text(), 7)]
        board = []
        for i, (text, spk, spk_name) in enumerate(scene_items, 1):
            words = re.findall(r"[A-Za-z][A-Za-z\-']+", text)
            proper = [w for w in words if w[0].isupper() and w.lower() not in ("the", "a", "an", "it", "this", "that", "and", "but", "so", "imagine")]
            keywords = list(dict.fromkeys(proper + sorted(words, key=len, reverse=True)))[:4]
            entry = {
                "scene": i, "narration": text,
                "est_duration_s": round(len(text.split()) / 2.6, 1),          # replaced by real TTS timing at render
                "visual": f"Stock footage of: {', '.join(keywords)}",
                "asset_query": " ".join(keywords[:2]),
                "asset_type": "stock_footage",
                "animation": "slow push-in" if i % 2 else "slow pan",
                "on_screen_text": " ".join(text.split()[:6]).rstrip(",.;:") if i == 1 else None,
                "highlight_words": keywords[:2],
                "transition": "cut" if i % 3 else "crossfade",
                "sfx": "whoosh" if i == 1 else None,
            }
            if chapters:
                entry["chapter"] = chapter_of[i - 1]
            if spk:
                entry["speaker"] = spk
                entry["speaker_name"] = spk_name or ("Host" if spk == "A" else "Agy")
            board.append(entry)
        # Owner feedback: visuals must match each scene's context. Ask the local LLM for a concrete, filmable
        # stock-footage search per scene; keep the keyword query as a fallback.
        try:
            found = {}
            for at in range(0, len(board), 30):  # an episode has too many scenes for one reply
                listing = "\n".join(f"{b['scene']}. {b['narration']}" for b in board[at:at + 30])
                text, _ = llm.complete(c, "writer", [
                    {"role": "system", "content": "You pick stock footage for educational videos."},
                    {"role": "user", "content": f"Topic: {meta.get('text', '')[:80]}\n\nScenes:\n{listing}\n\nFor each scene, give a 2 to 4 word stock-video "
                     "search phrase for something concrete and visible that matches what is being said (objects, places, actions; no names of people, "
                     "no abstract ideas). One line per scene, same order, format: <number>. <phrase>"}],
                    max_tokens=400, production_id=pid, task="visual_queries", temperature=0.3)
                found.update((int(m.group(1)), m.group(2).strip().strip('"')) for m in re.finditer(r"^\s*(\d+)[.)]\s*(.+)$", text, re.M))
            for b in board:
                if found.get(b["scene"]):
                    b["asset_query"], b["keyword_query"] = found[b["scene"]][:60], b["asset_query"]
        except Exception as e:
            board[0]["visual_query_error"] = str(e)[:200]
        save_artifact(c, pid, "storyboard", "storyboard/storyboard-v{v}.json", {
            "production_id": pid, "scenes": board, **({"chapters": [{k: ch.get(k) for k in ("title", "question", "model")} for ch in chapters]} if chapters else {})})
        set_status(c, pid, "tts", {"scenes": len(board)})
        return {"production_id": pid, "scenes": len(board)}
