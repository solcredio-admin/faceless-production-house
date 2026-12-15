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


MAC_BLENDER_BACKLOG = 2  # Blender videos allowed in flight at once; the rest are drawn on this server with stock footage


def draws_with_blender(c, pid):
    """Blender or stock for this production. Decided once, when first asked (the assets stage), then kept.
    Blender only while render.visuals is 'blender', the production has a style, the Mac renderer is on and was heard
    from in the last 5 minutes, and fewer than MAC_BLENDER_BACKLOG Blender videos are waiting for it."""
    kept = c.execute("SELECT visuals FROM productions WHERE id=%s", (pid,)).fetchone()[0]
    if kept:
        return kept == "blender"
    host = os.environ.get("WORKER_HOST", socket.gethostname())
    blender = c.execute(
        "SELECT s.value->>'visuals' = 'blender' AND coalesce(p.style, ch.strategy->>'style') IS NOT NULL "
        "AND coalesce((SELECT value->>'enabled' FROM settings WHERE key='mac_render'), 'true') = 'true' "
        "AND EXISTS (SELECT 1 FROM workers w WHERE w.host<>%s AND 'render' = ANY(string_to_array(w.kind, '+')) AND w.heartbeat_at > now() - interval '5 minutes') "
        "AND (SELECT count(*) FROM productions q WHERE q.visuals='blender' AND q.status IN ('assets','animating','rendering')) < %s "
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
        if payload.get("topic_id"):
            row = c.execute("SELECT id, channel_id FROM topics WHERE id=%s", (payload["topic_id"],)).fetchone()
        else:
            penalty = c.execute("SELECT (value->>'topic_penalty')::numeric FROM settings WHERE key='feedback'").fetchone()[0]
            row = c.execute(
                "SELECT t.id, t.channel_id FROM topics t WHERE t.channel_id=%s AND t.status IN ('candidate','research','approved') "
                "AND (t.qa->>'passed')::boolean AND (t.status='approved' OR (NOT %s AND t.score >= %s)) AND t.id NOT IN (SELECT topic_id FROM productions) "
                f"ORDER BY (t.status='approved') DESC, {learning.TOPIC_ORDER_SQL} DESC LIMIT 1",  # the owner's picks go first
                (payload["channel_id"], bool(cfg.get("require_topic_approval")), cfg["min_topic_score"], penalty)).fetchone()
        if not row:
            return {"started": None, "reason": "no eligible topic"}
        tid, ch = row
        today = date.today()
        pid = f"P-{today:%Y-%m}-{c.execute('SELECT nextval(%s)', ('production_seq',)).fetchone()[0]:04d}"
        path = WORK / "projects" / f"{today:%Y}" / f"{today:%m}" / pid
        strat = c.execute("SELECT strategy FROM channels WHERE id=%s", (ch,)).fetchone()[0]
        personas = [p["id"] for p in strat.get("personas", [])] or ["default"]
        speeds = [float(x) for x in strat.get("voice_speeds", [1.0])]
        pick = lambda col, opts: learning.choose(opts, learning.arm_stats(c, ch, col))  # each channel learns its own arms
        style = strat.get("style")
        if cfg.get("style_arms"):  # every registered style competes unless the channel lists its own
            style = pick("style", strat.get("styles") or style_registry.find())
        c.execute("INSERT INTO productions (id, channel_id, topic_id, format, template, hook_type, persona, voice_speed, status, storage_path, style) "
                  "VALUES (%s,%s,%s,'short-9x16',%s,%s,%s,%s,'scripting',%s,%s)",
                  (pid, ch, tid, pick("template", cfg["templates"]), pick("hook_type", cfg["hooks"]),
                   pick("persona", personas), pick("voice_speed", speeds), str(path), style))
        c.execute("UPDATE topics SET status='used' WHERE id=%s", (tid,))
        set_status(c, pid, "scripting", {"topic_id": tid})
        return {"started": pid, "topic_id": tid}


# ---------- script ----------

def sentences(text):
    return [s.strip() for s in re.split(r"(?<=[.!?])\s+(?=[A-Z\"'])", text) if 20 <= len(s.strip()) <= 400]


def fact_sheet(title, article):
    """Facts come only from sources we fetched, never from the model's memory."""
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


# Publishers whose pages may back up Wikipedia. Only pages the article itself cites are read.
SECOND_SOURCES = ("britannica.com", "nationalgeographic.com", "smithsonianmag.com", "history.com", "gov", "edu")


def trusted(url):
    u = urllib.parse.urlparse(url)
    host = u.hostname or ""
    return u.scheme == "https" and not u.path.lower().endswith(".pdf") and any(host == d or host.endswith("." + d) for d in SECOND_SOURCES)


class TrustedRedirects(urllib.request.HTTPRedirectHandler):
    """A redirect is refused before it is requested, not after: it could point inside our network."""
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return super().redirect_request(req, fp, code, msg, headers, newurl) if trusted(newurl) else None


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


def script(payload):
    pid = payload["production_id"]
    with db() as c:
        cfg = c.execute("SELECT value FROM settings WHERE key='content'").fetchone()[0]
        ch, title, bd, template, hook, status, persona_id, strat = c.execute(
            "SELECT p.channel_id, t.title, t.score_breakdown, p.template, p.hook_type, p.status, p.persona, ch.strategy FROM productions p "
            "JOIN topics t ON t.id=p.topic_id JOIN channels ch ON ch.id=p.channel_id WHERE p.id=%s", (pid,)).fetchone()
        persona = next((x for x in strat.get("personas", []) if x["id"] == persona_id), None)
        if status != "scripting":
            return {"skipped": f"status is {status}"}
        article = bd.get("article") or title
        sheet = fact_sheet(title, article)
        save_artifact(c, pid, "factsheet", "script/factsheet-v{v}.json", sheet)
        c.execute("DELETE FROM claims WHERE production_id=%s", (pid,))
        src = c.execute("INSERT INTO sources (url, publisher) VALUES (%s,'en.wikipedia.org') ON CONFLICT (url) DO UPDATE SET retrieved_at=now() RETURNING id", (sheet["source_url"],)).fetchone()[0]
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

        feedback, attempts = "", []
        revising = cfg.get("script_revision")
        if revising:
            import script_revision  # imports this module, so not at the top
            ok, attempts = script_revision.generate(
                c, sheet, persona, style_for(c, pid), cfg, quality_profile, target_words,
                role=cfg.get("script_llm", "writer"), attempts=cfg["script_attempts"], lessons=guidance,
                similarity=similarity, production_id=pid)
            if ok:
                last = attempts[-1]
                return accept(last["script"], last["checks"], attempts, parts=last["parts"], claims=last["claims"])
            c.commit()
        used_angles = {r[0] for r in c.execute("SELECT a.meta->>'angle' FROM artifacts a JOIN productions p ON p.id=a.production_id "
                                              "WHERE a.kind='script' AND p.channel_id=%s ORDER BY a.created_at DESC LIMIT 2", (ch,))}
        angle = random.choice([a for a in ANGLES if a not in used_angles])
        audience = learning.retention_lessons(c, ch)
        first_line = None
        if not revising:
            reply, _ = llm.complete(c, "writer", [
                {"role": "system", "content": "You write opening lines that stop people scrolling past short videos."},
                {"role": "user", "content": f"FACT SHEET about \"{sheet['topic']}\":\n{facts}\n\nWrite 5 different opening lines, one per line, numbered. "
                 f"Each is one sentence of 4 to {quality_profile['max_hook_words']} words. {HOOKS[hook]} Use only facts from the sheet. "
                 "Never announce the video. No em dashes or en dashes." + "".join(f"\n{x}" for x in audience)}],
                max_tokens=200, production_id=pid, task="hooks", temperature=0.9)
            first_line = pick_hook(reply, sheet, cfg, quality_profile["max_hook_words"])
        for attempt in range(0 if revising else cfg["script_attempts"]):
            prompt = (f"FACT SHEET about \"{sheet['topic']}\" (source: {sheet['source_url']}):\n{facts}\n\n"
                      f"Write narration for a 60-second vertical video, aim for {target_words} words "
                      f"(between {quality_profile['min_words']} and {quality_profile['max_words']}). "
                      f"Keep the first sentence to at most {quality_profile['max_hook_words']} words. "
                      f"Include at least {quality_profile['min_specificity']} concrete-detail points per 100 words, "
                      "using only names and numbers supported by the fact sheet.\n"
                      + (f"Begin with exactly this sentence: \"{first_line}\"\n" if first_line else f"Hook: {HOOKS[hook]}\n")
                      + f"Structure: {TEMPLATES[template]}\nAngle: {ANGLES[angle]}\n"
                      + (f"This channel's point of view: {strat['angle']}\n" if strat.get("angle") else "") +
                      "Rules: use ONLY facts from the fact sheet. Do not add any number, date or name that is not in it. "
                      "Plain spoken English. No headings, labels, timestamps, emojis or stage directions. "
                      "Tell the story itself: never describe the video or what the viewer will learn (no 'you'll learn', 'you'd see', 'today we'). "
                      "Never use em dashes or en dashes. End with one memorable closing line." + "".join(f"\n{x}" for x in audience) + lessons_txt + feedback)
            system = "You write accurate, engaging narration for short educational videos."
            if persona:
                system += f" Your voice: {persona['style']}."
            text, usage = llm.complete(c, "writer", [{"role": "system", "content": system}, {"role": "user", "content": prompt}],
                                       max_tokens=450, production_id=pid, task="script",
                                       temperature=persona.get("temperature") if persona else None)
            text = with_hook(clean_script(text), first_line)
            ok, checks, stray = script_qa(text, sheet, cfg, similarity(text), quality_profile)
            attempts.append({"attempt": attempt + 1, "checks": checks, "stray_numbers": stray, "words": len(text.split()),
                             "specificity": specificity(text), **usage})
            if ok:
                return accept(text, checks, attempts, angle=angle)
            failed = [k for k, v in checks.items() if not v]
            hints = {"no_meta_narration": "stop describing what the viewer will learn; state the facts directly as a story",
                     "specific": "name more concrete facts (names, places, numbers) from the fact sheet",
                     "short_hook": f"make the first sentence at most {(strat.get('qa') or {}).get('max_hook_words', 25)} words",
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

def storyboard(payload):
    pid = payload["production_id"]
    with db() as c:
        path, meta = latest(c, pid, "script")
        sents = re.split(r"(?<=[.!?])\s+", path.read_text().strip())
        # Owner feedback: footage must follow what is being said. One scene per sentence (very short ones merge
        # with the next), so each clip cuts in exactly when its sentence starts.
        scenes, cur = [], []
        for s in sents:
            cur.append(s)
            if len(" ".join(cur).split()) >= 7:
                scenes.append(" ".join(cur)); cur = []
        if cur:
            if scenes and len(" ".join(cur).split()) < 7:
                scenes[-1] += " " + " ".join(cur)
            else:
                scenes.append(" ".join(cur))
        board = []
        for i, text in enumerate(scenes, 1):
            words = re.findall(r"[A-Za-z][A-Za-z\-']+", text)
            proper = [w for w in words if w[0].isupper() and w.lower() not in ("the", "a", "an", "it", "this", "that", "and", "but", "so", "imagine")]
            keywords = list(dict.fromkeys(proper + sorted(words, key=len, reverse=True)))[:4]
            board.append({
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
            })
        # Owner feedback: visuals must match each scene's context. Ask the local LLM for a concrete, filmable
        # stock-footage search per scene; keep the keyword query as a fallback.
        try:
            listing = "\n".join(f"{b['scene']}. {b['narration']}" for b in board)
            text, _ = llm.complete(c, "writer", [
                {"role": "system", "content": "You pick stock footage for educational videos."},
                {"role": "user", "content": f"Topic: {meta.get('text', '')[:80]}\n\nScenes:\n{listing}\n\nFor each scene, give a 2 to 4 word stock-video "
                 "search phrase for something concrete and visible that matches what is being said (objects, places, actions; no names of people, "
                 "no abstract ideas). One line per scene, same order, format: <number>. <phrase>"}],
                max_tokens=400, production_id=pid, task="visual_queries", temperature=0.3)
            found = dict((int(m.group(1)), m.group(2).strip().strip('"')) for m in re.finditer(r"^\s*(\d+)[.)]\s*(.+)$", text, re.M))
            for b in board:
                if found.get(b["scene"]):
                    b["asset_query"], b["keyword_query"] = found[b["scene"]][:60], b["asset_query"]
        except Exception as e:
            board[0]["visual_query_error"] = str(e)[:200]
        save_artifact(c, pid, "storyboard", "storyboard/storyboard-v{v}.json", {"production_id": pid, "scenes": board})
        set_status(c, pid, "tts", {"scenes": len(board)})
        return {"production_id": pid, "scenes": len(board)}
