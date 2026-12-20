"""Phase 11: Multimodal Frame & Audio QA Inspection + Surgical Defect Classifier.

Inspects rendered videos with eyes and ears:
1. Keyframe extraction & signal/composition diagnostics (opening hook frame, scene midpoints,
   densest caption frame, final frame) via ffmpeg signalstats + optional vision LLM.
2. Audio diagnostics: silence gaps (>1.2s), speech rate variance (WPM across windows), and
   estimated voice-to-music SNR.
3. Surgical defect diagnosis: maps detected defects to the narrowest responsible stage
   (script / motion / subtitles / audio) for self-correcting auto-revision.
4. Graduated autonomy & safety circuit-breaker evaluation.
"""
import base64
import hashlib
import json
import math
import os
import re
import statistics
import subprocess
import tempfile
import urllib.request
from pathlib import Path

SILENCE_GAP_MAX_S = 1.2
MIN_HOOK_LUMA = 18.0
MIN_CONTRAST_RANGE = 24.0
MAX_WPM_CV = 0.45  # coefficient of variation threshold for erratic speech pacing


# ---------- Pure analytical functions (unit-tested) ----------

def _at(word):
    """When a word starts: words.json uses "s", a plain Whisper reply "start"."""
    return float(word.get("start", word.get("s", 0)) or 0)


def keyframe_timestamps(duration_s: float, scenes: list[dict] = None, words: list[dict] = None) -> list[dict]:
    """Select key timestamps to inspect: opening hook, scene midpoints, densest caption moment, and final frame. Pure."""
    dur = max(float(duration_s or 0), 1.0)
    picks = [{"label": "hook", "t": round(min(0.8, dur * 0.15), 2)}]

    # Up to 5 scene midpoints evenly distributed
    scene_list = scenes or []
    if scene_list:
        step = max(1, len(scene_list) // 5)
        for idx in range(0, len(scene_list), step):
            sc = scene_list[idx]
            s = float(sc.get("start_s", sc.get("start", 0)) or 0)
            e = float(sc.get("end_s", sc.get("end", 0)) or 0)
            if e > s:
                picks.append({"label": f"scene_{sc.get('scene', idx + 1)}", "t": round((s + e) / 2, 2)})
            if len(picks) >= 6:
                break

    # Densest 2-second caption window
    if words:
        best_t, best_n = None, 0
        for w in words:
            t0 = _at(w)
            n = sum(1 for x in words if t0 <= _at(x) <= t0 + 2.0)
            if n > best_n:
                best_n, best_t = n, t0 + 1.0
        if best_t is not None and best_t < dur:
            picks.append({"label": "densest_caption", "t": round(min(best_t, dur - 0.2), 2)})

    picks.append({"label": "final", "t": round(max(dur - 0.5, 0.1), 2)})

    # Deduplicate timestamps within 0.35s
    out = []
    for p in sorted(picks, key=lambda x: x["t"]):
        if not out or abs(p["t"] - out[-1]["t"]) >= 0.35:
            out.append(p)
    return out


def parse_silence_gaps(stderr_text: str, duration_s: float) -> list[dict]:
    """Parse ffmpeg silencedetect stderr into mid-video silence gaps (ignoring trailing/leading 0.4s). Pure."""
    gaps = []
    cur_start = None
    for line in (stderr_text or "").splitlines():
        m_s = re.search(r"silence_start:\s*([\d.]+)", line)
        if m_s:
            cur_start = float(m_s.group(1))
        m_e = re.search(r"silence_end:\s*([\d.]+)\s*\|\s*silence_duration:\s*([\d.]+)", line)
        if m_e:
            end_t, dur_t = float(m_e.group(1)), float(m_e.group(2))
            start_t = cur_start if cur_start is not None else max(0.0, end_t - dur_t)
            # Ignore brief lead-in or end tail
            if start_t > 0.4 and end_t < max(duration_s - 0.4, 0.5) and dur_t >= SILENCE_GAP_MAX_S:
                gaps.append({"start_s": round(start_t, 2), "end_s": round(end_t, 2), "duration_s": round(dur_t, 2)})
            cur_start = None
    return gaps


def speech_rate_stats(words: list[dict], duration_s: float) -> dict:
    """Compute overall WPM and 5-second windowed speech rate variance from Whisper word timings. Pure."""
    if not words or duration_s <= 0:
        return {"wpm": 0.0, "window_wpm_cv": 0.0, "ok": True}
    total_wpm = round(len(words) / (duration_s / 60.0), 1)
    win = 5.0
    bins = max(1, int(math.ceil(duration_s / win)))
    counts = [0] * bins
    for w in words:
        idx = min(bins - 1, max(0, int(_at(w) // win)))
        counts[idx] += 1
    wpms = [c * (60.0 / win) for c in counts if c > 0]
    if len(wpms) >= 3:
        mean = statistics.mean(wpms)
        cv = round(statistics.pstdev(wpms) / mean, 3) if mean > 0 else 0.0
    else:
        cv = 0.0
    ok = (95.0 <= total_wpm <= 235.0) and cv <= MAX_WPM_CV
    return {"wpm": total_wpm, "window_wpm_cv": cv, "ok": ok}


def analyze_frame_stats(frame_metrics: list[dict]) -> dict:
    """Evaluate extracted keyframe signal stats (YAVG, YMIN, YMAX, SATAVG) for visual defects. Pure."""
    issues = []
    for fm in frame_metrics or []:
        label = fm.get("label", "frame")
        yavg = float(fm.get("yavg", 128.0))
        ymin = float(fm.get("ymin", 0.0))
        ymax = float(fm.get("ymax", 255.0))
        contrast = ymax - ymin
        if label == "hook" and yavg < MIN_HOOK_LUMA:
            issues.append(f"dark_hook_frame ({yavg:.1f} luma)")
        elif contrast < MIN_CONTRAST_RANGE:
            issues.append(f"flat_or_broken_frame at {label} (contrast {contrast:.1f})")
    return {"frames_checked": len(frame_metrics or []), "issues": issues, "ok": not issues}


def diagnose_surgical_target(reasons: list[str], notes: str = "", multimodal: dict = None) -> tuple[str | None, str | None]:
    """Map defect reasons + multimodal diagnostics to the narrowest surgical revision target.
    Returns (target_kind, restart_status) or (None, None) if topic itself is bad or unfixable. Pure."""
    rset = set(reasons or [])
    low_notes = (notes or "").lower()
    mm = multimodal or {}

    # Bad topic -> never revise, reject the topic
    if {"boring_topic", "wrong_niche"} & rset:
        return None, None

    # 1. Audio / pronunciation / silence / SNR issues -> re-run tts + subtitles + render
    audio_issues = mm.get("audio", {}).get("issues") or []
    if (
        "bad_voice" in rset
        or audio_issues
        or any(k in low_notes for k in ("pronunciation", "silence gap", "audio", "snr", "voice"))
    ):
        return "audio", "tts"

    # 2. Caption clipping / timing / reading speed -> re-run subtitles + render
    if (
        "subtitles" in rset
        or any(k in low_notes for k in ("caption", "subtitle", "clipped text", "reading speed", "sync"))
    ):
        return "subtitles", "subtitles"

    # 3. Unclear/glitchy visual / dark hook / scene mismatch -> re-run animating + render (Blender scene_design + render)
    frame_issues = mm.get("visual", {}).get("issues") or []
    vision_issues = mm.get("vision", {}).get("issues") or []
    if (
        {"bad_visuals", "visual_mismatch"} & rset
        or frame_issues
        or vision_issues
        or any(k in low_notes for k in ("visual", "scene", "blender", "dark frame", "obscured", "geometry"))
    ):
        return "motion", "animating"

    # 4. Weak hook / flat takeaway / generic / meta narration / too long -> re-run script
    if (
        {"weak_hook", "too_generic", "too_long", "bad_pacing", "inaccurate"} & rset
        or any(k in low_notes for k in ("hook", "takeaway", "meta narration", "generic", "script", "flat"))
    ):
        return "script", "scripting"

    return None, None


def should_spot_check(production_id: str, sample_pct: int = 10) -> bool:
    """Deterministic uniform sampling for Tier 2 (Spot-Check) human audit sample. Pure."""
    pct = max(0, min(100, int(sample_pct)))
    if pct <= 0:
        return False
    if pct >= 100:
        return True
    bucket = int(hashlib.sha256(production_id.encode()).hexdigest()[:8], 16) % 100
    return bucket < pct


def check_circuit_breaker(metrics: dict, cfg: dict) -> tuple[bool, str | None]:
    """Evaluate safety circuit-breaker conditions for an autonomous channel. Pure."""
    if metrics.get("platform_strikes", 0) > 0:
        return True, f"Platform policy/strike warning detected ({metrics['platform_strikes']} in last 7d)"

    drop_pct = float(cfg.get("retention_drop_pct", 20))
    recent_ret = metrics.get("recent_7d_retention")
    rolling_ret = metrics.get("rolling_median_retention")
    if (
        recent_ret is not None
        and rolling_ret is not None
        and rolling_ret > 0
        and metrics.get("recent_7d_count", 0) >= 3
        and metrics.get("rolling_count", 0) >= 5
    ):
        drop = (rolling_ret - recent_ret) / rolling_ret * 100.0
        if drop > drop_pct:
            return True, f"7-day retention dropped {drop:.1f}% below rolling median ({recent_ret:.1f}% vs {rolling_ret:.1f}%)"

    max_rej = float(cfg.get("max_rejection_rate_pct", 65))
    min_sample = int(cfg.get("min_rejection_sample", 5))
    n_rev = int(metrics.get("recent_reviews", 0))
    rej_rate = float(metrics.get("recent_rejection_rate_pct", 0.0))
    if n_rev >= min_sample and rej_rate > max_rej:
        return True, f"Multimodal QA rejection rate spiked to {rej_rate:.0f}% across last {n_rev} reviews"

    return False, None


# ---------- FFmpeg + Optional Vision LLM Runners ----------

def _probe_signalstats(video_path: Path, t: float) -> dict:
    """Extract YAVG, YMIN, YMAX, SATAVG at one timestamp using ffmpeg signalstats."""
    cmd = [
        "ffmpeg", "-v", "info", "-ss", f"{t:.2f}", "-i", str(video_path),
        "-frames:v", "1", "-vf", "signalstats,metadata=print:file=-", "-f", "null", "-",
    ]
    p = subprocess.run(cmd, capture_output=True, text=True, timeout=20)
    out = p.stdout + "\n" + p.stderr
    vals = {}
    for key in ("YAVG", "YMIN", "YMAX", "SATAVG"):
        m = re.search(rf"lavfi\.signalstats\.{key}=([\d.]+)", out)
        if m:
            vals[key.lower()] = float(m.group(1))
    return vals


def _extract_jpeg(video_path: Path, t: float, dst: Path) -> bool:
    cmd = [
        "ffmpeg", "-y", "-loglevel", "error", "-ss", f"{t:.2f}", "-i", str(video_path),
        "-frames:v", "1", "-vf", "scale=540:-2", "-q:v", "4", str(dst),
    ]
    return subprocess.run(cmd, capture_output=True, timeout=20).returncode == 0 and dst.is_file()


def _detect_silence(video_path: Path, duration_s: float) -> list[dict]:
    cmd = [
        "ffmpeg", "-v", "info", "-i", str(video_path), "-vn",
        "-af", f"silencedetect=noise=-35dB:d={SILENCE_GAP_MAX_S}", "-f", "null", "-",
    ]
    p = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
    return parse_silence_gaps(p.stderr, duration_s)


def _measure_mean_volume_db(audio_path: Path) -> float | None:
    cmd = ["ffmpeg", "-v", "info", "-i", str(audio_path), "-af", "volumedetect", "-f", "null", "-"]
    p = subprocess.run(cmd, capture_output=True, text=True, timeout=20)
    m = re.search(r"mean_volume:\s*([-\d.]+)\s*dB", p.stderr)
    return float(m.group(1)) if m else None


def _run_vision_llm(frames: list[tuple[str, Path]], scenes: list[dict], vision_cfg: dict) -> dict:
    """Optional OpenAI-compatible multimodal vision pass when settings.llm.vision is configured."""
    if not vision_cfg or not vision_cfg.get("url") or not frames:
        return {"used": False, "issues": [], "ok": True}
    content = [{
        "type": "text",
        "text": (
            "Inspect these keyframes from an educational video. Check: "
            "(1) visual-to-narration alignment, (2) caption readability & safe-zone clipping, "
            "(3) broken/obscured 3D geometry or illegible callouts. "
            "Reply ONLY with JSON: {\"ok\": true|false, \"issues\": [\"...\"]}.\n"
            f"Scene narrations: {json.dumps([s.get('narration', '')[:120] for s in (scenes or [])[:6]])}"
        ),
    }]
    for label, path in frames[:5]:
        b64 = base64.b64encode(path.read_bytes()).decode("ascii")
        content.append({"type": "text", "text": f"Frame: {label}"})
        content.append({"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{b64}"}})
    headers = {"Content-Type": "application/json"}
    if vision_cfg.get("api_key_env") and os.environ.get(vision_cfg["api_key_env"]):
        headers["Authorization"] = f"Bearer {os.environ[vision_cfg['api_key_env']]}"
    body = json.dumps({
        "model": vision_cfg.get("model", "vision"),
        "messages": [{"role": "user", "content": content}],
        "max_tokens": 250,
        "temperature": 0.1,
    }).encode()
    try:
        req = urllib.request.Request(f"{vision_cfg['url'].rstrip('/')}/chat/completions", data=body, headers=headers)
        with urllib.request.urlopen(req, timeout=45) as r:
            txt = json.loads(r.read())["choices"][0]["message"]["content"]
        parsed = json.loads(re.search(r"\{.*\}", txt, re.S).group(0))
        issues = [str(x)[:160] for x in (parsed.get("issues") or [])]
        return {"used": True, "ok": bool(parsed.get("ok", not issues)), "issues": issues}
    except Exception as e:
        return {"used": False, "ok": True, "issues": [], "error": type(e).__name__}


def inspect_production(conn, pid: str) -> dict:
    """Run multimodal frame + audio diagnostics on a rendered production. Never raises on missing optional files."""
    from production import latest
    try:
        video_path, vmeta = latest(conn, pid, "render")
    except RuntimeError:
        return {"inspected": False, "reason": "no render artifact"}
    if not video_path.is_file():
        return {"inspected": False, "reason": "render file not on local disk"}

    try:
        spoken_s = latest(conn, pid, "narration")[1]["duration_s"]
    except Exception:
        spoken_s = None
    duration_s = float((vmeta or {}).get("duration_s") or spoken_s or 45.0)
    scenes, words = [], []
    try:
        scenes = json.loads(latest(conn, pid, "storyboard")[0].read_text()).get("scenes") or []
    except Exception:
        pass
    try:
        words = json.loads(latest(conn, pid, "words")[0].read_text())
    except Exception:
        pass

    stamps = keyframe_timestamps(duration_s, scenes, words)
    frame_metrics = []
    vision_res = {"used": False, "ok": True, "issues": []}

    llm_cfg_row = conn.execute("SELECT value FROM settings WHERE key='llm'").fetchone()
    vision_cfg = (llm_cfg_row[0] or {}).get("vision") if llm_cfg_row else None

    with tempfile.TemporaryDirectory() as tmp:
        extracted = []
        for st in stamps:
            try:
                stats = _probe_signalstats(video_path, st["t"])
                frame_metrics.append({**st, **stats})
                if vision_cfg:
                    dst = Path(tmp) / f"{st['label']}.jpg"
                    if _extract_jpeg(video_path, st["t"], dst):
                        extracted.append((st["label"], dst))
            except Exception:
                continue
        if vision_cfg and extracted:
            vision_res = _run_vision_llm(extracted, scenes, vision_cfg)

    visual = analyze_frame_stats(frame_metrics)

    # Audio diagnostics
    silence_gaps = []
    try:
        silence_gaps = _detect_silence(video_path, duration_s)
    except Exception:
        pass
    rate = speech_rate_stats(words, duration_s)
    snr_db = None
    try:
        narr_path, _ = latest(conn, pid, "narration")
        music_path, _ = latest(conn, pid, "music")
        if narr_path.is_file() and music_path.is_file():
            v_db = _measure_mean_volume_db(narr_path)
            m_db = _measure_mean_volume_db(music_path)
            if v_db is not None and m_db is not None:
                snr_db = round(v_db - (m_db - 10.0), 1)  # accounts for -24 LUFS bed + ducking
    except Exception:
        pass

    audio_issues = []
    if silence_gaps:
        audio_issues.append(f"{len(silence_gaps)} mid-video silence gap(s) >= {SILENCE_GAP_MAX_S}s")
    if not rate["ok"]:
        audio_issues.append(f"speech rate out of range ({rate['wpm']} wpm, cv={rate['window_wpm_cv']})")
    if snr_db is not None and snr_db < 6.0:
        audio_issues.append(f"low voice-to-music SNR ({snr_db} dB)")

    audio = {
        "silence_gaps": silence_gaps,
        "speech_rate": rate,
        "voice_to_music_snr_db": snr_db,
        "issues": audio_issues,
        "ok": not audio_issues,
    }

    return {
        "inspected": True,
        "frames": frame_metrics,
        "visual": visual,
        "audio": audio,
        "vision": vision_res,
        "ok": visual["ok"] and audio["ok"] and vision_res["ok"],
    }
