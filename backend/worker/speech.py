"""Speech stages: tts (Kokoro, per-channel voice) and subtitles (faster-whisper timings aligned to the script).

Subtitle text always comes from the script, never from ASR spelling; ASR only supplies the timing.
"""
import difflib, re

import numpy as np
import soundfile as sf

from production import db, latest, save_artifact, set_status

MODELS = "/models"
MAX_CPS = 22       # caption reading speed the review requires (p95, characters per second)
MIN_SPEED = 0.75   # slower than this and the narrator drags

ABBREV_END = re.compile(r"(?:^|\s)(?:(?:[A-Za-z]\.)+|(?:Mr|Mrs|Ms|Dr|Prof|St|Jr|Sr|vs|etc|Inc|Ltd|No)\.)[\"')\u201d]*$")

# Spoken-English expansions for units and symbols that Kokoro TTS reads awkwardly (e.g. "173.02 AU", "US$10").
# Used both before TTS synthesis and when expanding script words for Whisper alignment so sync stays exact.
_COMPOUND_UNITS = [
    (re.compile(r"\bUS\$\s*(\d+(?:[.,]\d+)?)\s*(thousand|million|billion|trillion)\b", re.I), r"\1 \2 US dollars"),
    (re.compile(r"\bUS\$\s*(\d+(?:[.,]\d+)?)\b"), r"\1 US dollars"),
    (re.compile(r"\$\s*(\d+(?:[.,]\d+)?)\s*(thousand|million|billion|trillion)\b", re.I), r"\1 \2 dollars"),
    (re.compile(r"\$\s*(\d+(?:[.,]\d+)?)\b"), r"\1 dollars"),
    (re.compile(r"€\s*(\d+(?:[.,]\d+)?)\b"), r"\1 euros"),
    (re.compile(r"£\s*(\d+(?:[.,]\d+)?)\b"), r"\1 pounds"),
    (re.compile(r"\b(\d+(?:[.,]\d+)?)\s*%"), r"\1 percent"),
    (re.compile(r"\b(\d+(?:[.,]\d+)?)\s*[x×]\b"), r"\1 times"),
    (re.compile(r"\b(\d+(?:[.,]\d+)?)\s*km/h\b"), r"\1 kilometers per hour"),
    (re.compile(r"\b(\d+(?:[.,]\d+)?)\s*km/s\b"), r"\1 kilometers per second"),
    (re.compile(r"\b(\d+(?:[.,]\d+)?)\s*m/s\b"), r"\1 meters per second"),
    (re.compile(r"\b(\d+(?:[.,]\d+)?)\s*mph\b", re.I), r"\1 miles per hour"),
    (re.compile(r"\b(\d+(?:[.,]\d+)?)\s*kWh\b"), r"\1 kilowatt hours"),
    (re.compile(r"\b(\d+(?:[.,]\d+)?)\s*GHz\b"), r"\1 gigahertz"),
    (re.compile(r"\b(\d+(?:[.,]\d+)?)\s*MHz\b"), r"\1 megahertz"),
    (re.compile(r"\b(\d+(?:[.,]\d+)?)\s*Hz\b"), r"\1 hertz"),
    (re.compile(r"\b(\d+(?:[.,]\d+)?)\s*TB\b"), r"\1 terabytes"),
    (re.compile(r"\b(\d+(?:[.,]\d+)?)\s*GB\b"), r"\1 gigabytes"),
    (re.compile(r"\b(\d+(?:[.,]\d+)?)\s*MB\b"), r"\1 megabytes"),
    (re.compile(r"\b(\d+(?:[.,]\d+)?)\s*GW\b"), r"\1 gigawatts"),
    (re.compile(r"\b(\d+(?:[.,]\d+)?)\s*MW\b"), r"\1 megawatts"),
    (re.compile(r"\b(\d+(?:[.,]\d+)?)\s*kW\b"), r"\1 kilowatts"),
    (re.compile(r"\b(\d+(?:[.,]\d+)?)\s*dB\b"), r"\1 decibels"),
    (re.compile(r"\b(\d+(?:[.,]\d+)?)\s*nm\b"), r"\1 nanometers"),
    (re.compile(r"\b(\d+(?:[.,]\d+)?)\s*AU\b"), r"\1 astronomical units"),
    (re.compile(r"\b(\d+(?:[.,]\d+)?)\s*(?:sq\s*km|km²)\b"), r"\1 square kilometers"),
    (re.compile(r"\b(\d+(?:[.,]\d+)?)\s*(?:sq\s*mi|mi²)\b"), r"\1 square miles"),
    (re.compile(r"\b(\d+(?:[.,]\d+)?)\s*km\b"), r"\1 kilometers"),
    (re.compile(r"\b(\d+(?:[.,]\d+)?)\s*cm\b"), r"\1 centimeters"),
    (re.compile(r"\b(\d+(?:[.,]\d+)?)\s*mm\b"), r"\1 millimeters"),
    (re.compile(r"\b(\d+(?:[.,]\d+)?)\s*kg\b"), r"\1 kilograms"),
    (re.compile(r"\b(\d+(?:[.,]\d+)?)\s*lbs?\b"), r"\1 pounds"),
    (re.compile(r"\b(\d+(?:[.,]\d+)?)\s*ft\b"), r"\1 feet"),
    (re.compile(r"\b(\d+(?:[.,]\d+)?)\s*°C\b"), r"\1 degrees Celsius"),
    (re.compile(r"\b(\d+(?:[.,]\d+)?)\s*°F\b"), r"\1 degrees Fahrenheit"),
    (re.compile(r"\bCO2\b"), "C O 2"),
    (re.compile(r"\bH2O\b"), "H 2 O"),
]
_TOKEN_UNITS = {
    "au": "astronomical units", "km/h": "kilometers per hour", "km/s": "kilometers per second",
    "m/s": "meters per second", "mph": "miles per hour", "kwh": "kilowatt hours",
    "ghz": "gigahertz", "mhz": "megahertz", "hz": "hertz",
    "tb": "terabytes", "gb": "gigabytes", "mb": "megabytes",
    "gw": "gigawatts", "mw": "megawatts", "kw": "kilowatts",
    "db": "decibels", "nm": "nanometers", "km": "kilometers", "cm": "centimeters",
    "mm": "millimeters", "kg": "kilograms", "lb": "pounds", "lbs": "pounds", "ft": "feet",
}
_ERA_UNITS = {"BC": "B C", "BCE": "B C E", "AD": "A D", "CE": "C E"}
_SPELLED_ACRONYMS = {
    "AI": "A I", "API": "A P I", "LLM": "L L M", "DNA": "D N A", "RNA": "R N A",
    "CPU": "C P U", "GPU": "G P U", "MRI": "M R I", "UK": "U K", "EU": "E U",
}


def split_sentences(text):
    """Split text into sentences without breaking abbreviations or initials like 'John J. Ray III' or 'Dr. Price'."""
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


def spoken_text(text):
    """Rewrite print units/abbreviations/acronyms into natural spoken English for TTS without altering display scripts."""
    out = text
    for pat, repl in _COMPOUND_UNITS:
        out = pat.sub(repl, out)
    out = re.sub(r"\b(BCE|BC|CE|AD)\b", lambda m: _ERA_UNITS[m.group(1)], out)
    out = re.sub(r"\b(" + "|".join(_SPELLED_ACRONYMS) + r")\b", lambda m: _SPELLED_ACRONYMS[m.group(1)], out)
    return out


def _spoken_subtokens(word, prev_word=""):
    """Map one display script word to the spoken sub-tokens Whisper is expected to hear."""
    bare = re.sub(r"^[\"'\u2018\u201c(]+|[,.;:!?\"'\u2019\u201d)]+$", "", word)
    prev_has_num = bool(re.search(r"\d$", re.sub(r"[,.;:!?]+$", "", prev_word)))
    if bare in _ERA_UNITS:
        return _ERA_UNITS[bare].split()
    if bare in _SPELLED_ACRONYMS:
        return _SPELLED_ACRONYMS[bare].split()
    if bare == "CO2":
        return ["C", "O", "2"]
    if bare == "H2O":
        return ["H", "2", "O"]
    if prev_has_num and bare.lower() in _TOKEN_UNITS:
        return _TOKEN_UNITS[bare.lower()].split()
    if re.fullmatch(r"US\$\d+(?:[.,]\d+)?", bare):
        return [bare[3:], "US", "dollars"]
    if re.fullmatch(r"\$\d+(?:[.,]\d+)?", bare):
        return [bare[1:], "dollars"]
    if re.fullmatch(r"\d+(?:[.,]\d+)?%", bare):
        return [bare[:-1], "percent"]
    if re.fullmatch(r"\d+(?:[.,]\d+)?[x×]", bare):
        return [bare[:-1], "times"]
    return [part for part in re.split(r"[\u2014\u2013\-]+", word) if _key(part)]


def tts_segments(script_text, turns, voice_profile):
    """Build [(sentence, voice_id, pause_after_s)] supporting both single-voice and 2-voice dialogue channels. Pure."""
    primary = voice_profile.get("voice", "am_michael")
    partner = voice_profile.get("partner_voice") or primary
    out = []
    if turns:
        for turn in turns:
            v = partner if turn.get("speaker") == "B" else primary
            sents = split_sentences(turn.get("text", ""))
            for idx, sent in enumerate(sents):
                if sent.strip():
                    pause = 0.18 if idx == len(sents) - 1 else 0.12
                    out.append((sent, v, pause))
    else:
        for sent in split_sentences(script_text):
            if sent.strip():
                out.append((sent, primary, 0.15))
    return out


def tts(payload):
    pid = payload["production_id"]
    from kokoro_onnx import Kokoro
    with db() as c:
        path, smeta = latest(c, pid, "script")
        voice, speed = c.execute("SELECT ch.voice_profile, p.voice_speed FROM productions p JOIN channels ch ON ch.id=p.channel_id WHERE p.id=%s", (pid,)).fetchone()
        voice = {**voice, "speed": float(speed or voice.get("speed", 1.0))}  # per-production speed arm
        k = Kokoro(f"{MODELS}/kokoro-v1.0.onnx", f"{MODELS}/voices-v1.0.bin")
        # One sentence at a time: Kokoro silently truncates long inputs (it dropped a whole closing line once).
        parts, sr = [], 24000
        turns = (smeta or {}).get("turns") or []
        segs = tts_segments(path.read_text(), turns, voice)
        voices_used = []
        for sent, vid, pause_s in segs:
            audio, sr = k.create(spoken_text(sent), voice=vid, speed=float(voice.get("speed", 1.0)), lang="en-us")
            parts += [audio, np.zeros(int(pause_s * sr), dtype=audio.dtype)]
            if vid not in voices_used:
                voices_used.append(vid)
        samples = np.concatenate(parts[:-1])
        peak = float(np.max(np.abs(samples))) or 1.0
        samples = samples / peak * 0.89  # -1 dBFS peak; loudness (LUFS) normalization happens in the Phase 5 mix
        import io
        buf = io.BytesIO(); sf.write(buf, samples, sr, format="WAV", subtype="PCM_16")
        dur = len(samples) / sr
        save_artifact(c, pid, "narration", "audio/narration-v{v}.wav", buf.getvalue(),
                      {"duration_s": round(dur, 2), "voice": voice, "voices_used": voices_used, "sample_rate": sr})
        set_status(c, pid, "subtitles", {"duration_s": round(dur, 1)})
        return {"production_id": pid, "duration_s": round(dur, 1), "voice": voice.get("voice"), "voices_used": voices_used}


def tokens(text):
    return re.findall(r"[A-Za-z0-9']+(?:[.,]\d+)?", text)


def _key(w):
    return re.sub(r"[^a-z0-9']", "", w.lower().replace("\u2019", "'").replace("\u2018", "'")).strip("'")


def join_numbers(asr_words):
    """Whisper returns "1,000" as "1" + ",000" and "50%" as "50" + "%": rejoin them so figures match the script."""
    out = []
    for w, s, e in asr_words:
        if out and re.match(r"[,.]\d|%$", w) and re.search(r"\d$", out[-1][0]):
            out[-1] = (out[-1][0] + w, out[-1][1], e)
        else:
            out.append((w, s, e))
    return out


def align(script_words, asr_words, audio_end=None):
    """Display words keep their punctuation; matching expands dashes and spoken units so ASR aligns cleanly."""
    owner, subs = [], []
    for i, w in enumerate(script_words):
        prev = script_words[i - 1] if i > 0 else ""
        for part in _spoken_subtokens(w, prev):
            if _key(part):
                owner.append(i); subs.append(part)
    timed = _align_tokens(subs, asr_words, audio_end)
    spans = {}
    for i, (_, s, e) in zip(owner, timed):
        a, b = spans.get(i, (s, e)); spans[i] = (min(a, s), max(b, e))
    out, last = [], 0.0
    for i, w in enumerate(script_words):  # words with no letters (a lone dash) borrow the previous end
        s, e = spans.get(i, (last, last))
        out.append((w, s, e)); last = e
    return out


def _align_tokens(script_words, asr_words, audio_end=None):
    """Give every script word a (start, end) using ASR timings. Pure function, unit-tested.
    asr_words: [(word, start, end)]. Unmatched script words are interpolated between neighbours."""
    a = [_key(w) for w in script_words]
    b = [_key(w) for w, _, _ in asr_words]
    times = [None] * len(a)
    for blk in difflib.SequenceMatcher(None, a, b, autojunk=False).get_matching_blocks():
        for k in range(blk.size):
            times[blk.a + k] = asr_words[blk.b + k][1:]
    if not any(times):
        raise RuntimeError("ASR matched no script words")
    i, n = 0, len(a)
    while i < n:  # fill each run of unmatched words evenly between its matched neighbours
        if times[i]:
            i += 1
            continue
        j = i
        while j < n and not times[j]:
            j += 1
        s = times[i - 1][1] if i > 0 else times[j][0]
        e = times[j][0] if j < n else s + 0.3 * (j - i)
        if audio_end and j == n:
            e = min(e, audio_end)  # trailing words must not run past the audio
        step = max(e - s, 0.02 * (j - i)) / (j - i)
        for k in range(i, j):
            times[k] = (round(s + (k - i) * step, 3), round(s + (k - i + 1) * step, 3))
        i = j
    return [(w, t[0], t[1]) for w, t in zip(script_words, times)]


def match_ratio(script_words, asr_words):
    raw_subs = [_key(p) for w in script_words for p in re.split(r"[\u2014\u2013\-]+", w) if _key(p)]
    exp_subs = [_key(p) for i, w in enumerate(script_words)
                for p in _spoken_subtokens(w, script_words[i - 1] if i > 0 else "") if _key(p)]
    # Compare letters, not words: Whisper splits and joins words its own way ("OpenAI's" / "open ai's",
    # "A.I." / "ai", "character.ai" / "character ai"), which wrongly counted as missing narration.
    asr_chars = "".join(_key(w) for w, _, _ in asr_words)
    best = 0.0
    for subs in (raw_subs, exp_subs):
        s = "".join(subs)
        m = difflib.SequenceMatcher(None, s, asr_chars, autojunk=False)
        best = max(best, sum(b.size for b in m.get_matching_blocks()) / max(len(s), 1))
    return round(best, 3)


def hold(cs, audio_end, min_s=0.8):
    """Keep each cue up until the next starts (at least min_s), as subtitle players expect."""
    out = []
    for i, (t, s, e) in enumerate(cs):
        nxt = cs[i + 1][1] if i + 1 < len(cs) else audio_end
        out.append((t, s, round(max(e, min(s + min_s, nxt)), 3)))
    return out


def even_out(cs, max_cps=None):
    """When Whisper skips a phrase, its words get squeezed into a gap of a few milliseconds and flash past.
    Widen the window around each too-fast cue until it can be read, then share that time by characters.
    Cues outside the window keep their times; narration that is simply too fast stays too fast."""
    max_cps, cs = max_cps or MAX_CPS, [list(x) for x in cs]
    rate = lambda a, b: sum(len(cs[k][0]) for k in range(a, b + 1)) / max(cs[b][2] - cs[a][1], 0.01)
    for i in range(len(cs)):
        if len(cs[i][0]) / max(cs[i][2] - cs[i][1], 0.01) <= max_cps:
            continue
        a = b = i
        while rate(a, b) > max_cps and (a > 0 or b < len(cs) - 1):
            a, b = (a - 1, b) if a > 0 and (b == len(cs) - 1 or i - a <= b - i) else (a, b + 1)
        t, total = cs[a][1], sum(len(cs[k][0]) for k in range(a, b + 1))
        span = cs[b][2] - cs[a][1]
        for k in range(a, b + 1):
            cs[k][1], t = round(t, 3), t + span * len(cs[k][0]) / total
            cs[k][2] = round(t, 3)
    return [tuple(x) for x in cs]


def cues(words, max_chars=42, max_s=3.2):
    """Group timed words into one-line cues: <= 42 chars, <= 3.2 s, break after sentence ends."""
    out, cur = [], []
    for w in words:
        if cur and (len(" ".join(x[0] for x in cur + [w])) > max_chars or w[2] - cur[0][1] > max_s):
            out.append(cur); cur = []
        cur.append(w)
        if re.search(r"[.!?]$", w[0]):
            out.append(cur); cur = []
    if cur:
        out.append(cur)
    nodash = lambda t: re.sub(r"\s*[\u2014\u2013]\s*", ", ", t)  # owner rule: never show em/en dashes
    return [(nodash(" ".join(x[0] for x in c)), c[0][1], c[-1][2]) for c in out]


def ts(t, sep):
    h, r = divmod(t, 3600); m, s = divmod(r, 60)
    return f"{int(h):02d}:{int(m):02d}:{int(s):02d}{sep}{int(round((s % 1) * 1000)):03d}"


def slower(speed, p95):
    """Voice speed that brings captions under MAX_CPS (rounded down, 2% to spare), or None at the floor. Pure."""
    if speed <= MIN_SPEED:
        return None
    return max(MIN_SPEED, int(speed * MAX_CPS / p95 * 98) / 100)


def subtitles(payload):
    pid = payload["production_id"]
    from faster_whisper import WhisperModel
    with db() as c:
        script_text = latest(c, pid, "script")[0].read_text()
        wav, nmeta = latest(c, pid, "narration")
        audio, sr = sf.read(str(wav), dtype="float32")
        audio16 = np.interp(np.arange(0, len(audio), sr / 16000), np.arange(len(audio)), audio).astype("float32")
        audio16 = np.concatenate([audio16, np.zeros(16000, dtype="float32")])  # Whisper drops the last words if audio ends abruptly
        model = WhisperModel("base.en", device="cpu", compute_type="int8", cpu_threads=5, download_root=f"{MODELS}/hf")
        segs, info = model.transcribe(audio16, word_timestamps=True, vad_filter=False)
        asr = [(w.word.strip(), float(w.start), float(w.end)) for s in segs for w in s.words]  # plain floats: numpy types break JSON
        asr = join_numbers(asr)
        script_words = script_text.split()
        audio_s = len(audio) / sr
        timed = align(script_words, asr, audio_end=audio_s)  # keeps the script's own words and punctuation for display
        cs = even_out(hold(cues(timed), audio_s))
        srt = "\n".join(f"{i}\n{ts(s, ',')} --> {ts(e, ',')}\n{t}\n" for i, (t, s, e) in enumerate(cs, 1))
        vtt = "WEBVTT\n\n" + "\n".join(f"{ts(s, '.')} --> {ts(e, '.')}\n{t}\n" for t, s, e in cs)
        ratio = match_ratio(script_words, asr)
        rates = sorted(len(t) / max(e - s, 0.01) for t, s, e in cs)
        cps, p95 = rates[-1], rates[int(0.95 * (len(rates) - 1))]
        qa = {"asr_words": len(asr), "script_words": len(script_words), "aligned_ratio": ratio,
              "max_chars_per_line": max(len(t) for t, _, _ in cs), "max_chars_per_second": round(cps, 1),
              "p95_chars_per_second": round(p95, 1), "sync_ok": ratio >= 0.9, "reading_speed_ok": p95 <= MAX_CPS, "line_length_ok": all(len(t) <= 42 for t, _, _ in cs),
              "within_audio": cs[-1][2] <= audio_s + 0.05, "audio_s": round(audio_s, 2), "last_cue_end": cs[-1][2]}
        if not (qa["sync_ok"] and qa["within_audio"]):  # narration doesn't match the script: stop, don't pass it on
            raise RuntimeError(f"subtitle sync check failed (narration may be missing words): {qa}")
        # The review rejects captions that go by too fast, and only a slower narration changes that: fix it before rendering.
        if not qa["reading_speed_ok"] and c.execute("SELECT source FROM productions WHERE id=%s", (pid,)).fetchone()[0] == "auto":
            speed = slower(float(nmeta["voice"]["speed"]), p95)
            if speed is None:
                raise RuntimeError(f"captions too fast to read even at voice speed {MIN_SPEED}: {qa}")
            c.execute("UPDATE productions SET voice_speed=%s WHERE id=%s", (speed, pid))
            set_status(c, pid, "tts", {"slower_voice": speed, "p95_chars_per_second": qa["p95_chars_per_second"]})
            return {"production_id": pid, "slower_voice": speed, **qa}
        save_artifact(c, pid, "words", "subtitles/words-v{v}.json", [{"w": w, "s": s, "e": e} for w, s, e in timed])
        save_artifact(c, pid, "srt", "subtitles/captions-v{v}.srt", srt, qa)
        save_artifact(c, pid, "vtt", "subtitles/captions-v{v}.vtt", vtt)
        set_status(c, pid, "assets", qa)  # Phase 5 picks up from here: assets, render, media QA
        return {"production_id": pid, **qa}
