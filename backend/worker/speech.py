"""Speech stages: tts (Kokoro, per-channel voice) and subtitles (faster-whisper timings aligned to the script).

Subtitle text always comes from the script, never from ASR spelling; ASR only supplies the timing.
"""
import difflib, re

import numpy as np
import soundfile as sf

from production import db, latest, save_artifact, set_status

MODELS = "/models"


def tts(payload):
    pid = payload["production_id"]
    from kokoro_onnx import Kokoro
    with db() as c:
        path, _ = latest(c, pid, "script")
        voice, speed = c.execute("SELECT ch.voice_profile, p.voice_speed FROM productions p JOIN channels ch ON ch.id=p.channel_id WHERE p.id=%s", (pid,)).fetchone()
        voice = {**voice, "speed": float(speed or voice.get("speed", 1.0))}  # per-production speed arm
        k = Kokoro(f"{MODELS}/kokoro-v1.0.onnx", f"{MODELS}/voices-v1.0.bin")
        # One sentence at a time: Kokoro silently truncates long inputs (it dropped a whole closing line once).
        parts, sr = [], 24000
        for sent in re.split(r"(?<=[.!?])\s+", path.read_text().strip()):
            if sent.strip():
                audio, sr = k.create(sent, voice=voice.get("voice", "am_michael"), speed=float(voice.get("speed", 1.0)), lang="en-us")
                parts += [audio, np.zeros(int(0.15 * sr), dtype=audio.dtype)]  # short pause between sentences (owner: opening felt slow)
        samples = np.concatenate(parts[:-1])
        peak = float(np.max(np.abs(samples))) or 1.0
        samples = samples / peak * 0.89  # -1 dBFS peak; loudness (LUFS) normalization happens in the Phase 5 mix
        import io
        buf = io.BytesIO(); sf.write(buf, samples, sr, format="WAV", subtype="PCM_16")
        dur = len(samples) / sr
        save_artifact(c, pid, "narration", "audio/narration-v{v}.wav", buf.getvalue(), {"duration_s": round(dur, 2), "voice": voice, "sample_rate": sr})
        set_status(c, pid, "subtitles", {"duration_s": round(dur, 1)})
        return {"production_id": pid, "duration_s": round(dur, 1), "voice": voice.get("voice")}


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
    """Display words keep their punctuation; matching uses sub-tokens split on dashes ("eclipses—long")."""
    owner, subs = [], []
    for i, w in enumerate(script_words):
        for part in re.split(r"[\u2014\u2013\-]+", w):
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
    subs = [_key(p) for w in script_words for p in re.split(r"[\u2014\u2013\-]+", w) if _key(p)]
    m = difflib.SequenceMatcher(None, subs, [_key(w) for w, _, _ in asr_words], autojunk=False)
    return round(sum(b.size for b in m.get_matching_blocks()) / max(len(subs), 1), 3)


def hold(cs, audio_end, min_s=0.8):
    """Keep each cue up until the next starts (at least min_s), as subtitle players expect."""
    out = []
    for i, (t, s, e) in enumerate(cs):
        nxt = cs[i + 1][1] if i + 1 < len(cs) else audio_end
        out.append((t, s, round(max(e, min(s + min_s, nxt)), 3)))
    return out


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


def subtitles(payload):
    pid = payload["production_id"]
    from faster_whisper import WhisperModel
    with db() as c:
        script_text = latest(c, pid, "script")[0].read_text()
        wav, _ = latest(c, pid, "narration")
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
        cs = hold(cues(timed), audio_s)
        srt = "\n".join(f"{i}\n{ts(s, ',')} --> {ts(e, ',')}\n{t}\n" for i, (t, s, e) in enumerate(cs, 1))
        vtt = "WEBVTT\n\n" + "\n".join(f"{ts(s, '.')} --> {ts(e, '.')}\n{t}\n" for t, s, e in cs)
        ratio = match_ratio(script_words, asr)
        rates = sorted(len(t) / max(e - s, 0.01) for t, s, e in cs)
        cps, p95 = rates[-1], rates[int(0.95 * (len(rates) - 1))]
        qa = {"asr_words": len(asr), "script_words": len(script_words), "aligned_ratio": ratio,
              "max_chars_per_line": max(len(t) for t, _, _ in cs), "max_chars_per_second": round(cps, 1),
              "p95_chars_per_second": round(p95, 1), "sync_ok": ratio >= 0.9, "reading_speed_ok": p95 <= 22, "line_length_ok": all(len(t) <= 42 for t, _, _ in cs),
              "within_audio": cs[-1][2] <= audio_s + 0.05, "audio_s": round(audio_s, 2), "last_cue_end": cs[-1][2]}
        if not (qa["sync_ok"] and qa["within_audio"]):  # narration doesn't match the script: stop, don't pass it on
            raise RuntimeError(f"subtitle sync check failed (narration may be missing words): {qa}")
        save_artifact(c, pid, "words", "subtitles/words-v{v}.json", [{"w": w, "s": s, "e": e} for w, s, e in timed])
        save_artifact(c, pid, "srt", "subtitles/captions-v{v}.srt", srt, qa)
        save_artifact(c, pid, "vtt", "subtitles/captions-v{v}.vtt", vtt)
        set_status(c, pid, "assets", qa)  # Phase 5 picks up from here: assets, render, media QA
        return {"production_id": pid, **qa}
