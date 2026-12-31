"""Measure a reference video and draft a style from the measurements. Run through bin/fph.

Only numbers leave this module: no frame, audio or on-screen words from the reference is ever written to disk
outside a temporary folder that is deleted when the command ends. Use it on your own files, or on videos you have
the rights to.
"""
import collections, csv, io, json, os, re, shutil, subprocess, sys, tempfile
from datetime import date, datetime
from pathlib import Path

import numpy as np

import style_registry

ROOT = Path(__file__).resolve().parent.parent
LOG = Path(os.environ.get("REFERENCE_LOG") or ROOT / "logs" / "reference-sources.log")  # gitignored
FPS = 15           # analysis frame rate
W, H = 90, 160     # analysis frame size
ID = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")


def run(cmd, **kw):
    return subprocess.run(cmd, capture_output=True, check=True, timeout=1800, **kw)


# ---------- source ----------

def download(url, folder, extra=()):
    run(["yt-dlp", "--ignore-config", "--no-cache-dir", "--no-playlist", "--no-part", "--max-filesize", "500M", *extra,
         "-f", "bv*[height<=1920]+ba/b[height<=1920]/b", "-o", str(Path(folder) / "ref.%(ext)s"), "--", url])
    files = [p for p in Path(folder).iterdir() if p.is_file()]
    if len(files) != 1:
        raise SystemExit(f"yt-dlp did not produce one video file (got {len(files)})")
    return files[0]


# ---------- measurements ----------

def probe(path):
    d = json.loads(run(["ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", str(path)]).stdout)
    v = next((s for s in d["streams"] if s["codec_type"] == "video"), None)
    if not v:
        raise SystemExit("the reference has no video stream")
    w, h = v["width"], v["height"]
    if any(abs(int(s.get("rotation", 0))) == 90 for s in v.get("side_data_list", [])):
        w, h = h, w
    return {"width": w, "height": h, "duration_s": float(d["format"]["duration"]),
            "has_audio": any(s["codec_type"] == "audio" for s in d["streams"])}


def frames(path):
    """The whole video, small and in memory, as floats 0..1: (n, H, W, 3)."""
    raw = run(["ffmpeg", "-v", "error", "-i", str(path), "-vf", f"fps={FPS},scale={W}:{H}", "-pix_fmt", "rgb24",
               "-f", "rawvideo", "-"]).stdout
    return np.frombuffer(raw, np.uint8).reshape(-1, H, W, 3).astype(np.float32) / 255


def transition_kind(f, a, b):
    """What happens between the last steady frame a and the first steady frame b."""
    if b - a <= 1:
        return "cut"
    A, B, mid = f[a], f[b], f[a + 1:b]
    delta = B - A
    energy = float((delta * delta).sum()) or 1e-9
    blend, switch = [], []
    for F in mid:
        alpha = float(((F - A) * delta).sum()) / energy
        blend.append(float(np.abs(F - (A + np.clip(alpha, 0, 1) * delta)).mean()))
        switch.append(float(np.minimum(np.abs(F - A).mean(axis=2), np.abs(F - B).mean(axis=2)).mean()))
    if np.mean(switch) < 0.04 and np.mean(switch) < np.mean(blend):
        return "wipe"      # every pixel is already old or new picture
    if np.mean(blend) < 0.04:
        return "crossfade"
    return "other"


def shots(f):
    """(cut times, transition kinds) from frame differences."""
    if len(f) < 3:
        return [], []
    diff = np.abs(np.diff(f, axis=0)).mean(axis=(1, 2, 3))
    floor = float(np.median(diff))
    active = diff > max(0.015, floor * 3)
    times, kinds, i = [], [], 0
    while i < len(diff):
        if not active[i]:
            i += 1
            continue
        j = i
        while j < len(diff) and active[j]:
            j += 1
        a, b = i, j  # frames either side of the busy run
        change = float(np.abs(f[b] - f[a]).mean())
        if change > 0.08 and (b - a) <= FPS * 1.5:
            times.append(round((a + b) / 2 / FPS, 2))
            kinds.append(transition_kind(f, a, b))
        i = j
    return times, kinds


def shift(a, b):
    """Pixels b moved relative to a (dx, dy), by phase correlation."""
    window = np.outer(np.hanning(a.shape[0]), np.hanning(a.shape[1]))
    fa, fb = np.fft.rfft2((a - a.mean()) * window), np.fft.rfft2((b - b.mean()) * window)
    cross = fb * np.conj(fa)
    corr = np.fft.irfft2(cross / (np.abs(cross) + 1e-9), s=a.shape)
    y, x = np.unravel_index(np.argmax(corr), corr.shape)
    return ((x + a.shape[1] // 2) % a.shape[1] - a.shape[1] // 2,
            (y + a.shape[0] // 2) % a.shape[0] - a.shape[0] // 2)


def camera_move(first, last):
    """static, pan-left, pan-right, push-in or pull-out between two frames of one shot."""
    g1, g2 = first.mean(axis=2), last.mean(axis=2)
    # zoom: does enlarging one frame explain the other better than leaving it alone?
    def zoomed(g, k):
        ys = np.clip(((np.arange(H) - H / 2) / k + H / 2).astype(int), 0, H - 1)
        xs = np.clip(((np.arange(W) - W / 2) / k + W / 2).astype(int), 0, W - 1)
        return g[np.ix_(ys, xs)]
    same = float(np.abs(g2 - g1).mean())
    if same < 0.006:
        return "static"
    dx, _ = shift(g1, g2)
    errors = {"push-in": min(float(np.abs(g2 - zoomed(g1, k)).mean()) for k in (1.04, 1.08, 1.12)),
              "pull-out": min(float(np.abs(g1 - zoomed(g2, k)).mean()) for k in (1.04, 1.08, 1.12))}
    if abs(dx) >= 3:
        errors["pan-left" if dx > 0 else "pan-right"] = float(np.abs(g2 - np.roll(g1, dx, axis=1)).mean())
    best = min(errors, key=errors.get)
    return best if errors[best] < same * 0.8 else "static"


def motion(f, cuts):
    edges = [0, *[int(t * FPS) for t in cuts], len(f)]
    found = []
    for a, b in zip(edges, edges[1:]):
        a, b = a + 4, b - 4  # stay clear of the transitions
        if b - a >= FPS // 2:
            found.append(camera_move(f[a], f[min(b - 1, a + FPS)]))
    return collections.Counter(found)


def kmeans(pixels, k=5, rounds=20):
    """(colours, share of pixels), biggest first. Seeded from the pixels' brightness spread, so runs repeat."""
    order = np.argsort(pixels.sum(axis=1))
    centres = pixels[order[np.linspace(0, len(order) - 1, k).astype(int)]].copy()
    for _ in range(rounds):
        label = ((pixels[:, None] - centres[None]) ** 2).sum(axis=2).argmin(axis=1)
        for i in range(k):
            if (label == i).any():
                centres[i] = pixels[label == i].mean(axis=0)
    share = np.bincount(label, minlength=k) / len(label)
    keep = np.argsort(-share)
    return centres[keep][share[keep] > 0], share[keep][share[keep] > 0]


def hexed(c):
    return "#" + "".join(f"{int(round(v * 255)):02x}" for v in c)


def palette(f):
    pixels = f[::max(1, len(f) // 60)].reshape(-1, 3)
    pixels = pixels[::max(1, len(pixels) // 20000)]
    colours, share = kmeans(pixels)
    luma = lambda c: float(c @ [0.2126, 0.7152, 0.0722])
    sat = lambda c: float(c.max() - c.min())
    bg = colours[0]
    rest = list(colours[1:]) or [1 - bg]
    text = max(rest, key=lambda c: abs(luma(c) - luma(bg)))
    if abs(luma(text) - luma(bg)) < 0.4:  # too faint to read: use white or black instead
        text = np.ones(3) if luma(bg) < 0.5 else np.zeros(3)
    others = sorted((c for c in rest if not np.array_equal(c, text)), key=sat, reverse=True) or [text]
    chosen = {"bg": hexed(bg), "text": hexed(text), "accent": hexed(others[0]), "secondary": hexed(others[min(1, len(others) - 1)])}
    return chosen, [(hexed(c), round(float(s), 2)) for c, s in zip(colours, share)]


def text_stats(path, duration, folder, samples=24):
    """Size and position of on-screen words. The words themselves are never kept."""
    if not shutil.which("tesseract"):
        return None
    heights, centres, with_text = [], [], 0
    n = max(1, min(samples, int(duration * 2)))
    for i in range(n):
        png = Path(folder) / "frame.png"
        run(["ffmpeg", "-y", "-v", "error", "-ss", f"{(i + 0.5) * duration / n:.2f}", "-i", str(path),
             "-frames:v", "1", "-vf", "scale=540:960", str(png)])
        if not png.exists():
            continue
        tsv = run(["tesseract", str(png), "stdout", "--psm", "11", "tsv"]).stdout.decode(errors="replace")
        png.unlink()
        found = [r for r in csv.DictReader(io.StringIO(tsv), delimiter="\t", quoting=csv.QUOTE_NONE)
                 if r["text"] and float(r["conf"]) >= 70 and len(re.findall(r"[A-Za-z0-9]", r["text"])) >= 2]
        with_text += bool(found)
        heights += [int(r["height"]) * 2 for r in found]  # in 1920 px frame units
        centres += [(int(r["top"]) + int(r["height"]) / 2) / 960 for r in found]
    if not heights:
        return {"frames_sampled": n, "frames_with_text": 0}
    return {"frames_sampled": n, "frames_with_text": with_text, "median_height_px": int(np.median(heights)),
            "large_height_px": int(np.percentile(heights, 90)), "median_center_y": round(float(np.median(centres)), 2),
            "share_by_third": [round(sum(a <= c < a + 1 / 3 for c in centres) / len(centres), 2) for a in (0, 1 / 3, 2 / 3)]}


def loudness(path):
    log = run(["ffmpeg", "-nostats", "-i", str(path), "-af", "ebur128=peak=true", "-f", "null", "-"]).stderr.decode(errors="replace")
    last = lambda pattern: float(m[-1]) if (m := re.findall(pattern, log)) else None
    points = [(float(t), float(s)) for t, s in re.findall(r"t: *([\d.]+) .*?S: *(-?[\d.]+)", log)]
    windows = collections.defaultdict(list)
    for t, s in points:
        if s > -70 and t >= 3:  # short-term needs 3 s to fill
            windows[int(t // 5) * 5].append(s)
    return {"integrated_lufs": last(r"I:\s+(-?[\d.]+) LUFS"), "range_lu": last(r"LRA:\s+(-?[\d.]+) LU"),
            "true_peak_db": last(r"Peak:\s+(-?[\d.]+) dBFS"),
            "short_term_by_5s": [(k, round(float(np.mean(v)), 1)) for k, v in sorted(windows.items())]}


def transients(path, rate=16000):
    """Times of sudden high-frequency bursts. Includes drum hits and hard consonants, so an upper bound for SFX."""
    pcm = run(["ffmpeg", "-v", "error", "-i", str(path), "-ac", "1", "-ar", str(rate), "-f", "s16le", "-"]).stdout
    x = np.frombuffer(pcm, np.int16).astype(np.float32) / 32768
    size, hop = 512, 256
    if len(x) < size:
        return []
    spec = np.abs(np.fft.rfft(np.lib.stride_tricks.sliding_window_view(x, size)[::hop] * np.hanning(size), axis=1))
    flux = np.maximum(np.diff(spec[:, 64:], axis=0), 0).sum(axis=1)  # rises above 2 kHz
    threshold = max(float(np.median(flux)) * 8, float(flux.max()) * 0.15, 1.0)
    out = []
    for i in np.flatnonzero(flux > threshold):
        t = (i + 1) * hop / rate
        if not out or t - out[-1] > 0.25:
            out.append(round(float(t), 2))
    return out


def shots_detail(f, cuts, kinds, fps=FPS):
    """Per-shot breakdown (numbers only) for VIDEO.md decomposition."""
    edges = [0.0, *cuts, round(len(f) / fps, 2)]
    trans_in = ["start", *kinds]
    out = []
    for idx, (a_s, b_s) in enumerate(zip(edges, edges[1:]), 1):
        i0 = min(max(int(a_s * fps), 0), max(len(f) - 1, 0))
        i1 = min(max(int(b_s * fps) - 1, i0), max(len(f) - 1, 0))
        mv = camera_move(f[i0], f[i1]) if len(f) and i1 > i0 else "static"
        luma = round(float(f[i0:i1 + 1].mean()), 2) if len(f) else 0.0
        out.append({
            "shot": idx, "start_s": round(a_s, 2), "end_s": round(b_s, 2),
            "duration_s": round(b_s - a_s, 2), "transition_in": trans_in[idx - 1],
            "camera_move": mv, "avg_luma": luma,
        })
    return out


def analyse(path, folder):
    info = probe(path)
    f = frames(path)
    cuts, kinds = shots(f)
    edges = [0.0, *cuts, info["duration_s"]]
    lengths = [round(b - a, 2) for a, b in zip(edges, edges[1:])]
    colours, clusters = palette(f)
    hits = transients(path) if info["has_audio"] else []
    return {**info, "shot_lengths": lengths, "shots_detail": shots_detail(f, cuts, kinds),
            "cuts_per_minute": round(len(cuts) / info["duration_s"] * 60, 1),
            "transitions": collections.Counter(kinds), "motion": motion(f, cuts), "palette": colours, "clusters": clusters,
            "text": text_stats(path, info["duration_s"], folder),
            "loudness": loudness(path) if info["has_audio"] else None,
            "transients_per_10s": round(len(hits) / info["duration_s"] * 10, 1),
            "transients_on_cuts": sum(any(abs(h - c) <= 0.2 for h in hits) for c in cuts), "cuts": len(cuts)}


# ---------- draft ----------

def style_json(style_id, a):
    median = float(np.median(a["shot_lengths"]))
    tempo, wpm = ("fast", 175) if median < 2.5 else ("medium", 155) if median < 5 else ("slow", 135)
    low = round(min(max(float(np.percentile(a["shot_lengths"], 10)), 0.5), 19), 1)
    high = round(max(min(float(np.percentile(a["shot_lengths"], 90)), 20), low), 1)
    return {"id": style_id, "name": f"Draft from reference {style_id}", "pacing": {"tempo": tempo, "words_per_minute": wpm},
            "shot_length_s": {"min": low, "max": high}, "palette": a["palette"],
            "fonts": {"display": "Anton", "body": "DejaVu Sans"},
            "transitions": [k for k, _ in a["transitions"].most_common() if k != "other"] or ["cut"],
            "camera_moves": [k for k, _ in a["motion"].most_common(3)] or ["static"],
            "text_animations": ["pop-in"], "vfx": [], "sfx_pack": "punchy-clicks" if a["transients_per_10s"] >= 5 else "soft-ticks",
            "voiceover": {"engine": "kokoro", "voice": "am_adam", "speed": 1.0}, "aspect_ratio": "9:16",
            "render_engine": "eevee", "motion": "motion/graph.txt"}


def skill_md(style_id, style, a):
    t = a["text"] or {}
    place = "no readable text was found" if not t.get("median_height_px") else (
        f"text about {t['median_height_px']} px high on a 1080x1920 frame, centred {int(t['median_center_y'] * 100)}% down")
    return (f"---\nname: {style_id}\ndescription: DRAFT. Say in one line which topics this look suits.\n---\n# {style_id}\n\n"
            "## When to use\n- TODO: fill in before approving.\n\n## How to apply\n"
            f"- {style['pacing']['tempo']} pacing, shots of {style['shot_length_s']['min']} to {style['shot_length_s']['max']} s.\n"
            f"- Transitions: {', '.join(style['transitions'])}. Camera: {', '.join(style['camera_moves'])}.\n"
            f"- Reference measurement: {place}.\n\n## Reviewer checks\n"
            "- Text stays inside the 9:16 safe area (60 px sides) and above the caption zone.\n"
            "- No em or en dashes on screen.\n- Nothing imitates a real publisher's logo, font or frame.\n")


def analysis_md(source, a):
    t, loud = a["text"], a["loudness"]
    rows = [("Source", source), ("Analysed", date.today().isoformat()),
            ("Frame", f"{a['width']}x{a['height']}" + ("" if abs(a["width"] / a["height"] - 9 / 16) < 0.01 else " (not 9:16, positions are approximate)")),
            ("Duration", f"{a['duration_s']:.1f} s"), ("Cuts", f"{a['cuts']} ({a['cuts_per_minute']} per minute)"),
            ("Shot length", f"median {np.median(a['shot_lengths']):.1f} s, shortest {min(a['shot_lengths'])} s, longest {max(a['shot_lengths'])} s"),
            ("Transitions", ", ".join(f"{k} {n}" for k, n in a["transitions"].most_common()) or "none found"),
            ("Camera motion by shot", ", ".join(f"{k} {n}" for k, n in a["motion"].most_common()) or "not measurable"),
            ("Colour shares", ", ".join(f"{c} {int(s * 100)}%" for c, s in a["clusters"]))]
    if t is None:
        rows.append(("On-screen text", "not measured (tesseract is not installed)"))
    elif not t.get("median_height_px"):
        rows.append(("On-screen text", f"none read in {t['frames_sampled']} sampled frames"))
    else:
        top, mid, low = (int(x * 100) for x in t["share_by_third"])
        rows += [("On-screen text", f"in {t['frames_with_text']} of {t['frames_sampled']} sampled frames"),
                 ("Text height (1920 px frame)", f"median {t['median_height_px']} px, large {t['large_height_px']} px"),
                 ("Text position", f"centre {int(t['median_center_y'] * 100)}% down; top {top}%, middle {mid}%, bottom {low}%")]
    if loud:
        rows += [("Loudness", f"{loud['integrated_lufs']} LUFS, range {loud['range_lu']} LU, true peak {loud['true_peak_db']} dBFS"),
                 ("Short-term LUFS by 5 s", ", ".join(f"{s}s {v}" for s, v in loud["short_term_by_5s"]) or "too short"),
                 ("Sharp sounds", f"{a['transients_per_10s']} per 10 s; {a['transients_on_cuts']} of {a['cuts']} cuts have one")]
    else:
        rows.append(("Audio", "none"))
    return ("# Reference analysis\n\nNumbers only. No frames, audio or text from the reference are stored.\n\n| Measure | Value |\n|---|---|\n"
            + "".join(f"| {k} | {str(v).replace('|', '%7C')} |\n" for k, v in rows)
            + "\n## How far to trust this\n"
            "- Cuts and transition types come from frame differences. Fast movement can be read as a cut, a transition during\n"
            "  camera movement can be missed, and slides or zoom transitions show as \"other\".\n"
            "- Camera motion is estimated and mistakes moving subjects for a moving camera.\n"
            "- Sharp sounds include drum hits and hard consonants, so treat the SFX density as an upper bound.\n"
            "- NOT measured, left at defaults in style.json: words per minute, fonts, text animations, vfx, voice, render engine.\n")


def video_md(source, a):
    """rea-video style structured VIDEO.md blueprint (numbers and structural tags only)."""
    t = a.get("text") or {}
    loud = a.get("loudness") or {}
    lines = [
        "# VIDEO.md (Reference Blueprint)", "",
        f"- Source: {source}",
        f"- Frame: {a['width']}x{a['height']}, {a['duration_s']:.1f} s, {a['cuts']} cuts ({a['cuts_per_minute']}/min)",
        f"- Palette: bg={a['palette']['bg']}, text={a['palette']['text']}, accent={a['palette']['accent']}, secondary={a['palette']['secondary']}",
        f"- Audio: LUFS={loud.get('integrated_lufs', 'n/a')}, transients/10s={a['transients_per_10s']}, on_cuts={a['transients_on_cuts']}/{a['cuts']}",
        f"- Text: median_h={t.get('median_height_px', 'none')}px, center_y={t.get('median_center_y', 'n/a')}",
        "", "## Shot-by-Shot Timeline", "",
        "| Shot | Start | End | Dur (s) | Transition | Camera | Luma |",
        "|---|---|---|---|---|---|---|",
    ]
    for s in (a.get("shots_detail") or [])[:40]:
        lines.append(f"| {s['shot']} | {s['start_s']}s | {s['end_s']}s | {s['duration_s']} | {s['transition_in']} | {s['camera_move']} | {s['avg_luma']} |")
    return "\n".join(lines) + "\n"


LLM_STYLE_SCHEMA = {
    "type": "object",
    "required": ["name", "tempo", "words_per_minute", "look", "transitions", "camera_moves", "text_animations", "vfx", "sfx_pack", "voice_speed", "skill_summary"],
    "properties": {
        "name": {"type": "string"},
        "tempo": {"enum": ["slow", "medium", "fast"]},
        "words_per_minute": {"type": "integer", "minimum": 110, "maximum": 210},
        "look": {"enum": ["3d", "dialogue", "flat", "blocks", "marker", "clay"]},
        "transitions": {"type": "array", "minItems": 1, "items": {"enum": ["cut", "crossfade", "wipe", "slide", "zoom", "draw-on"]}},
        "camera_moves": {"type": "array", "minItems": 1, "items": {"enum": ["static", "push-in", "pull-out", "pan-left", "pan-right", "orbit"]}},
        "text_animations": {"type": "array", "minItems": 1, "items": {"type": "string"}},
        "vfx": {"type": "array", "items": {"type": "string"}},
        "sfx_pack": {"type": "string", "pattern": "^[a-z0-9]+(-[a-z0-9]+)*$"},
        "voice_speed": {"type": "number", "minimum": 0.85, "maximum": 1.25},
        "skill_summary": {"type": "string"},
    },
}


def draft_style(style_id, a, video_md_text, llm_fn=None):
    """Build style.json + optional LLM skill summary from VIDEO.md; falls back cleanly to deterministic style_json()."""
    base = style_json(style_id, a)
    if not llm_fn:
        return base, None
    system = ("You are a motion-design director. Given a VIDEO.md reference blueprint (numbers and shot timeline only), "
              "output a clean FPHouse style spec JSON. Never use em or en dashes.")
    try:
        raw = llm_fn(system, video_md_text, LLM_STYLE_SCHEMA)
        d = json.loads(raw) if isinstance(raw, str) else raw
        clean = lambda s: re.sub("[\u2014\u2013]", "-", str(s)).strip()
        candidate = {
            **base,
            "name": clean(d.get("name") or base["name"])[:80],
            "pacing": {"tempo": d["tempo"], "words_per_minute": int(d["words_per_minute"])},
            "look": d["look"],
            "transitions": d["transitions"] or base["transitions"],
            "camera_moves": d["camera_moves"] or base["camera_moves"],
            "text_animations": [clean(x) for x in (d.get("text_animations") or base["text_animations"]) if clean(x)][:5] or ["pop-in"],
            "vfx": [clean(x) for x in (d.get("vfx") or []) if clean(x)][:5],
            "sfx_pack": d["sfx_pack"] if ID.match(str(d.get("sfx_pack", ""))) else base["sfx_pack"],
            "voiceover": {**base["voiceover"], "speed": round(float(d["voice_speed"]), 2)},
        }
        style_registry.validate(candidate, json.loads((style_registry.STYLES / "schema.json").read_text()))
        return candidate, clean(d.get("skill_summary") or "")[:200]
    except Exception as e:
        if hasattr(e, "retry_at"):  # llm.BudgetWait: the job waits for the subscriptions
            raise
        return base, None


def write_draft(style_id, source, a, llm_fn=None):
    folder = style_registry.write_dir() / style_id
    md_video = video_md(source, a)
    style, summary = draft_style(style_id, a, md_video, llm_fn=llm_fn)
    style_registry.validate(style, json.loads((style_registry.STYLES / "schema.json").read_text()))
    (folder / "motion").mkdir(parents=True)
    (folder / "reference").mkdir()
    (folder / "style.json").write_text(json.dumps(style, indent=2) + "\n")
    sk = skill_md(style_id, style, a)
    if summary:
        sk = sk.replace("- TODO: fill in before approving.", f"- {summary}")
    (folder / "SKILL.md").write_text(sk)
    (folder / "reference" / "analysis.md").write_text(analysis_md(source, a))
    (folder / "reference" / "VIDEO.md").write_text(md_video)
    (folder / "trends.md").write_text(f"# Trends: {folder.name}\n\nChecked: not yet\n\n## Sources\n\nnone\n\n## SFX presets\n\nnone\n\n## VFX presets\n\nnone\n")
    (folder / "DRAFT").write_text("Awaiting approval. Register with: bin/fph style-approve " + style_id + " --tags a,b\n")
    # the preview: our own sample words at the measured size and height, never anything from the reference
    t = a["text"] or {}
    size = min(max(t.get("large_height_px", 130), 60), 220)
    y = int(min(max(t.get("median_center_y", 0.4), 0.1), 0.75) * 1920)
    (folder / "motion" / "graph.txt").write_text("color=c=${bg}:s=1080x1920:r=30:d=4,ass=filename=scene.ass,format=yuv420p[v]\n")
    (folder / "motion" / "scene.ass").write_text(
        "[Script Info]\nScriptType: v4.00+\nPlayResX: 1080\nPlayResY: 1920\n\n[V4+ Styles]\n"
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, "
        "ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding\n"
        f"Style: Display,${{font_display}},{size},&H00FFFFFF,&H00FFFFFF,&H00000000,&H00000000,0,0,0,0,100,100,0,0,1,0,0,5,60,60,0,1\n\n"
        "[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n"
        f"Dialogue: 0,0:00:00.20,0:00:04.00,Display,,0,0,0,,{{\\pos(540,{y})\\1c${{text_ass}}\\fad(200,0)}}SAMPLE HEADLINE\n"
        f"Dialogue: 0,0:00:00.80,0:00:04.00,Display,,0,0,0,,{{\\pos(540,{y + size + 20})\\1c${{accent_ass}}\\fad(200,0)}}42\n")
    return folder


# ---------- commands ----------

def from_reference(ref, style_id, rights):
    is_url = re.match(r"^https?://", ref, re.I) is not None
    style_id = style_id or f"ref-{datetime.now():%Y%m%d-%H%M%S}"
    if not ID.match(style_id):
        raise SystemExit("--id must be lowercase letters, digits and single hyphens")
    if style_registry.folder_of(style_id).exists():
        raise SystemExit(f"styles/{style_id} already exists")
    if is_url and not rights:
        raise SystemExit("For a URL, add --i-have-rights to confirm you may analyse this video.")
    if not is_url and not Path(ref).is_file():
        raise SystemExit(f"no such file: {ref}")
    source = ref if is_url else f"local file {Path(ref).name}"
    LOG.parent.mkdir(exist_ok=True)
    with LOG.open("a") as log:  # written before any download, so failed runs are on record too
        log.write(f"{datetime.now().isoformat(timespec='seconds')}\t{style_id}\t{source}\n")
    with tempfile.TemporaryDirectory(prefix="fph-ref-") as tmp:  # the download and any frame die with this folder
        try:
            path = download(ref, tmp) if is_url else Path(ref).resolve()
            result = analyse(path, tmp)
        except subprocess.CalledProcessError as e:
            raise SystemExit(f"{e.cmd[0]} failed: {(e.stderr or b'').decode(errors='replace')[-600:]}")
    return write_draft(style_id, re.sub("[\u2014\u2013]", "-", source), result)


def approve(style_id, tags):
    folder = style_registry.write_dir() / style_id
    if not ID.match(style_id) or not (folder / "DRAFT").is_file():
        raise SystemExit(f"styles/{style_id} is not a draft")
    if "TODO" in (folder / "SKILL.md").read_text():
        raise SystemExit(f"fill in the TODO in styles/{style_id}/SKILL.md first")
    if not tags:
        raise SystemExit("--tags is needed: the storyboard stage finds styles by tag")
    style_registry.load(style_id, draft=True)
    entries = [*(style_registry.extra_registry() if style_registry.EXTRA else style_registry.registry()), {"id": style_id, "tags": tags}]
    lines = ",\n".join("    " + json.dumps(e) for e in entries)
    (style_registry.write_dir() / "registry.json").write_text('{\n  "styles": [\n' + lines + "\n  ]\n}\n")
    (folder / "DRAFT").unlink()


def command(args):
    if args.command == "style-approve":
        approve(args.id, [t.strip() for t in args.tags.split(",") if t.strip()])
        print(f"registered {args.id}")
        return
    folder = from_reference(args.reference, args.id, args.i_have_rights)
    preview = Path(tempfile.gettempdir()) / f"{folder.name}-preview.mp4"
    style_registry.render_example(folder.name, preview, draft=True)
    print((folder / "reference" / "analysis.md").read_text())
    print(f"Draft (NOT registered): {folder}\nPreview: {preview}\n"
          f"Review it, fill in SKILL.md, then: bin/fph style-approve {folder.name} --tags ...")
