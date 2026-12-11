"""Edit decisions: an LLM cuts the recorded narration into scenes and cues. Replaces the keyword storyboard.

Runs at the start of the assets stage (word timings exist only after subtitles) when
settings.content.edit_decisions is on. The model picks word ranges and cues; narration, timestamps and
counted numbers are taken from the recording here, so it cannot reword or invent them.
Prompt: prompts/storyboard.md. Reply contract: schemas/storyboard.schema.json.
"""
import hashlib, json, re
from pathlib import Path

import llm
import style_registry
from animate import number_value

# The repo root locally, /app in the container.
ROOT = next((p for p in Path(__file__).resolve().parents if (p / "schemas").is_dir()), Path("/app"))
RETRIES = 2
ABBREVIATION = re.compile(r"^(?:(?:[A-Za-z]\.)+|(?:Mr|Mrs|Ms|Dr|St|Jr|Sr|vs)\.)$")
API_UNSUPPORTED = {"minimum", "maximum", "minItems", "pattern"}  # checked locally; structured outputs rejects them


def schema():
    return json.loads((ROOT / "schemas" / "storyboard.schema.json").read_text())


def api_schema(node):
    if isinstance(node, dict):
        return {k: api_schema(v) for k, v in node.items() if k not in API_UNSUPPORTED}
    return [api_schema(v) for v in node] if isinstance(node, list) else node


def sentence_ends(words):
    ends = {i for i, w in enumerate(words) if re.search(r"[.!?][\"')”]*$", w["w"]) and not ABBREVIATION.match(w["w"])}
    return ends | {len(words) - 1}


def _plain(text):
    return re.findall(r"[a-z0-9$%]+(?:[.,'][a-z0-9]+)*", text.lower().replace("’", "'"))


def check(reply, words, style, asset_ids, audio_s):
    """Everything the schema cannot say. Raises ValueError with a reason the model can act on."""
    style_registry.validate(reply, schema(), "storyboard")
    spoken = set(_plain(" ".join(w["w"] for w in words)))
    expected, ends = 0, sentence_ends(words)
    for n, sc in enumerate(reply["scenes"], 1):
        a, b = sc["first_word"], sc["last_word"]

        def fail(why):
            raise ValueError(f"scene {n} (words {a} to {b}): {why}")
        if a != expected or not a <= b < len(words):
            fail(f"must start at word {expected} and stay inside the narration")
        expected = b + 1
        crossed = [i for i in range(a, b) if i in ends]
        if crossed:
            fail(f"crosses the sentence end at word {crossed[0]}")
        if sc["visual"] == "stock" and not any(q.strip() for q in sc["footage_queries"]):
            fail("stock needs a footage query")
        if sc["visual"] == "asset" and sc["asset_id"] not in asset_ids:
            fail(f"asset_id {sc['asset_id']!r} is not a listed asset")
        if sc["transition"] not in style["transitions"]:
            fail(f"transition must be one of {style['transitions']}")
        cued = sc["word_pops"] + sc["count_ups"] + [c["word"] for c in sc["callouts"]]
        if any(not a <= i <= b for i in cued):
            fail("a motion cue points outside the scene")
        for i in sc["count_ups"]:
            if not number_value(words[i]["w"]):
                fail(f"count_ups word {i} ({words[i]['w']!r}) is not a countable figure")
        for c in sc["callouts"]:
            if not 0 < len(c["text"].split()) <= 3 or not set(_plain(c["text"])) <= spoken:
                fail(f"callout {c['text']!r} must be at most 3 words taken from the narration")
        for cue in sc["sfx"] + sc["vfx"]:
            if not 0 <= cue["at_s"] <= audio_s:
                fail(f"cue time {cue['at_s']} is outside the recording")
        for cue in sc["vfx"]:
            if cue["kind"] not in style["vfx"]:
                fail(f"vfx must be one of {style['vfx']}")
        if re.search("[—–]", json.dumps(sc, ensure_ascii=False)):
            fail("no em or en dashes")
    if expected != len(words):
        raise ValueError(f"scenes stop at word {expected - 1}; the last word is {len(words) - 1}")


def to_board(reply, words, audio_s):
    """The reply plus what the recording knows, in the shape the later stages read."""
    scenes = []
    for n, sc in enumerate(reply["scenes"], 1):
        a, b = sc["first_word"], sc["last_word"]
        start = 0.0 if n == 1 else words[a]["s"]
        end = words[b + 1]["s"] if b + 1 < len(words) else audio_s
        queries = [q.strip()[:60] for q in sc["footage_queries"] if q.strip()]
        text = lambda i: words[i]["w"].strip(".,;:!?\"'")
        scenes.append({
            "scene": n, "narration": " ".join(w["w"] for w in words[a:b + 1]),
            "start_s": round(start, 3), "end_s": round(end, 3), "est_duration_s": round(end - start, 3),
            "visual": sc["visual"], "asset_id": sc["asset_id"] if sc["visual"] == "asset" else "",
            "asset_query": queries[0] if queries else "", "keyword_query": " ".join(queries[1:]),
            "transition": sc["transition"], "highlight_words": [c["text"] for c in sc["callouts"]],
            "motion": {"word_pops": [{"at_s": words[i]["s"], "text": text(i)} for i in sc["word_pops"]],
                       "count_ups": [{"at_s": words[i]["s"], "word": words[i]["w"]} for i in sc["count_ups"]],
                       "callouts": [{"at_s": words[c["word"]]["s"], "text": c["text"]} for c in sc["callouts"]]},
            "sfx": sc["sfx"], "vfx": sc["vfx"]})
    return {"version": 2, "music_mood": reply["music_mood"], "scenes": scenes}


def words_sha(words):
    return hashlib.sha256(json.dumps(words, sort_keys=True).encode()).hexdigest()


def decide(conn, words, style_id, assets, audio_s, role="claude", production_id=None, commit=lambda: None, note=""):
    style = {k: v for k, v in style_registry.load(style_id).items() if k != "dir"}
    payload = {"words": [[i, w["w"], round(w["s"], 2), round(w["e"], 2)] for i, w in enumerate(words)],
               "audio_s": round(audio_s, 2), "style": style, "assets": assets, **({"owner_note": note} if note else {})}
    messages = [{"role": "system", "content": (ROOT / "prompts" / "storyboard.md").read_text().split("<!-- talking-head -->")[0].strip()},
                {"role": "user", "content": json.dumps(payload, ensure_ascii=False)}]
    ids = {a["id"] for a in assets.get("held", [])}
    rejected = []
    for attempt in range(RETRIES + 1):
        text, _ = llm.complete(conn, role, messages, max_tokens=4000, production_id=production_id,
                               task="storyboard_edit", schema=api_schema(schema()))
        commit()  # the tokens are spent even if this reply is rejected
        try:
            reply = json.loads(text)
            check(reply, words, style, ids, audio_s)
            return {**to_board(reply, words, audio_s), "style_id": style_id, "words_sha": words_sha(words),
                    "attempts": attempt + 1, "rejected": rejected}
        except ValueError as e:  # includes JSONDecodeError
            error = str(e)
            rejected.append(error)
            messages = messages[:2] + [{"role": "assistant", "content": text},
                                       {"role": "user", "content": f"Rejected: {error}. Return the whole corrected JSON."}]
    raise RuntimeError(f"storyboard failed validation {RETRIES + 1} times: {error}")
