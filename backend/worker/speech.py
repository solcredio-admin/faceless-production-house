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
        voice = c.execute("SELECT ch.voice_profile FROM productions p JOIN channels ch ON ch.id=p.channel_id WHERE p.id=%s", (pid,)).fetchone()[0]
        k = Kokoro(f"{MODELS}/kokoro-v1.0.onnx", f"{MODELS}/voices-v1.0.bin")
        samples, sr = k.create(path.read_text(), voice=voice.get("voice", "am_michael"), speed=float(voice.get("speed", 1.0)), lang="en-us")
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


def align(script_words, asr_words):
    """Give every script word a (start, end) using ASR timings. Pure function, unit-tested.
    asr_words: [(word, start, end)]. Unmatched script words are interpolated between neighbours."""
    a = [w.lower().strip("'") for w in script_words]
    b = [re.sub(r"[^a-z0-9']", "", w.lower()).strip("'") for w, _, _ in asr_words]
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
        step = max(e - s, 0.05 * (j - i)) / (j - i)
        for k in range(i, j):
            times[k] = (round(s + (k - i) * step, 3), round(s + (k - i + 1) * step, 3))
        i = j
    return [(w, t[0], t[1]) for w, t in zip(script_words, times)]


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
    return [(" ".join(x[0] for x in c), c[0][1], c[-1][2]) for c in out]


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
        model = WhisperModel("base.en", device="cpu", compute_type="int8", cpu_threads=5, download_root=f"{MODELS}/hf")
        segs, info = model.transcribe(audio16, word_timestamps=True, vad_filter=False)
        asr = [(w.word.strip(), w.start, w.end) for s in segs for w in s.words]
        script_words = script_text.split()
        timed = align([re.sub(r"[^A-Za-z0-9'.,]", "", w) or w for w in script_words], asr)
        timed = [(orig, s, e) for orig, (_, s, e) in zip(script_words, timed)]  # keep original punctuation for display
        cs = cues(timed)
        srt = "\n".join(f"{i}\n{ts(s, ',')} --> {ts(e, ',')}\n{t}\n" for i, (t, s, e) in enumerate(cs, 1))
        vtt = "WEBVTT\n\n" + "\n".join(f"{ts(s, '.')} --> {ts(e, '.')}\n{t}\n" for t, s, e in cs)
        matched = sum(1 for x, y in zip([w.lower() for w in tokens(script_text)], [re.sub(r"[^a-z0-9']", "", w.lower()) for w, _, _ in asr]) if x == y)
        cps = max(len(t) / max(e - s, 0.01) for t, s, e in cs)
        qa = {"asr_words": len(asr), "script_words": len(script_words), "positional_match": matched,
              "max_chars_per_line": max(len(t) for t, _, _ in cs), "max_chars_per_second": round(cps, 1),
              "reading_speed_ok": cps <= 25, "line_length_ok": all(len(t) <= 42 for t, _, _ in cs),
              "audio_s": round(info.duration, 2), "last_cue_end": cs[-1][2]}
        save_artifact(c, pid, "words", "subtitles/words-v{v}.json", [{"w": w, "s": s, "e": e} for w, s, e in timed])
        save_artifact(c, pid, "srt", "subtitles/captions-v{v}.srt", srt, qa)
        save_artifact(c, pid, "vtt", "subtitles/captions-v{v}.vtt", vtt)
        set_status(c, pid, "assets", qa)  # Phase 5 picks up from here: assets, render, media QA
        return {"production_id": pid, **qa}
