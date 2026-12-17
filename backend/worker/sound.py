"""Music bed and sound effects, used by both renderers.

Tracks you have the rights to go in MUSIC_DIR (default $WORK_DIR/library/music, optional mood subfolders or
mood-prefixed filenames); one is picked per video. With none there, a smooth crossfaded chord bed is
synthesised here. Licensed SFX from SFX_LIBRARY_DIR (default $WORK_DIR/library/sfx) registered in
sfx/manifest.json are used when present; otherwise effects are synthesised. `music` / `sfx` set to false in
settings.render turn either off.
"""
import json, os, tempfile, zlib
from pathlib import Path

from production import WORK, latest, save_artifact

ROOT = next((p for p in Path(__file__).resolve().parents if (p / "sfx").is_dir()), Path("/app"))
STEREO = "aresample=48000,aformat=sample_fmts=fltp:channel_layouts=stereo"
LIMIT = 10 ** (-2.0 / 20)   # -2 dBTP: AAC encoding overshoots the limiter slightly
AUDIO = {".mp3", ".m4a", ".wav", ".flac", ".ogg"}
# Map pipeline cue kinds to sfx/manifest.json kinds.
MANIFEST_KIND = {
    "sfx_hit": "impact",
    "sfx_pop": "pop",
    "sfx_whoosh": "whoosh",
    "sfx_riser": "riser",
    "sfx_click": "click",
}
# Map rich edutainment formula moods onto the owned mood folders in MUSIC_DIR.
MOOD_MAP = {
    "curious": "curious",
    "wonder": "curious",
    "discovery": "curious",
    "tense": "tense",
    "tension": "tense",
    "upbeat": "upbeat",
    "upbeat_curiosity": "upbeat",
    "warm": "warm",
    "documentary": "warm",
}
# (lavfi source, filters, gain in the mix)
SFX = {
    "sfx_hit": ("aevalsrc=0.8*sin(2*PI*(110-90*t)*t)*exp(-8*t):d=0.5", "lowpass=f=900", -8),
    "sfx_pop": ("aevalsrc=0.6*sin(2*PI*660*t)*exp(-30*t):d=0.2", "lowpass=f=3000", -12),
    "sfx_whoosh": ("anoisesrc=d=0.35:c=pink:a=0.7:r=48000", "highpass=f=500,lowpass=f=5000,afade=t=in:d=0.2,afade=t=out:st=0.2:d=0.15", -14),
    "sfx_riser": ("anoisesrc=d=0.6:c=pink:a=0.6:r=48000", "highpass=f=300,lowpass=f=4500,afade=t=in:d=0.45,afade=t=out:st=0.5:d=0.1", -13),
    "sfx_click": ("aevalsrc=0.5*sin(2*PI*1200*t)*exp(-45*t):d=0.12", "highpass=f=600", -14),
}
CHORDS = [(220.0, 261.63, 329.63), (196.0, 246.94, 293.66), (174.61, 220.0, 261.63), (207.65, 261.63, 311.13)]


def library_track(seed, mood=""):
    """Pick a licensed track from MUSIC_DIR, preferring a matching mood subfolder or filename when mood is set."""
    folder = Path(os.environ.get("MUSIC_DIR") or WORK / "library" / "music")
    if not folder.is_dir():
        return None
    tracks = []
    if mood:
        raw_slug = "".join(c for c in mood.lower() if c.isalnum() or c in "-_")
        slug = MOOD_MAP.get(raw_slug, raw_slug)
        if slug:
            sub = folder / slug
            if sub.is_dir():
                tracks = sorted(p for p in sub.glob("*") if p.suffix.lower() in AUDIO)
            if not tracks:
                tracks = sorted(p for p in folder.glob("*") if p.suffix.lower() in AUDIO and slug in p.stem.lower())
    if not tracks:
        tracks = sorted(p for p in folder.glob("*") if p.suffix.lower() in AUDIO)
    return tracks[zlib.crc32(seed.encode()) % len(tracks)] if tracks else None


def library_sfx(seed, kind, pack="", *, manifest=None, sfx_dir=None):
    """Pick a verified licensed SFX file from SFX_LIBRARY_DIR + sfx/manifest.json, or None to fall back to synth."""
    want = MANIFEST_KIND.get(kind, kind)
    folder = Path(sfx_dir) if sfx_dir else Path(os.environ.get("SFX_LIBRARY_DIR") or WORK / "library" / "sfx")
    mpath = Path(manifest) if manifest else ROOT / "sfx" / "manifest.json"
    if not (folder.is_dir() and mpath.is_file()):
        return None
    try:
        files = json.loads(mpath.read_text()).get("files", [])
    except (OSError, ValueError):
        return None
    matches = [f for f in files if f.get("kind") == want and (folder / f["file"]).is_file()]
    if pack:
        packed = [f for f in matches if f.get("pack") == pack]
        if packed:
            matches = packed
    if not matches:
        return None
    pick = matches[zlib.crc32(f"{seed}:{kind}".encode()) % len(matches)]
    return folder / pick["file"]


def synth(source, filters, out):
    from render import run   # here, not at the top: render imports this module
    run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", source, "-af", filters, "-ac", "2", "-ar", "48000", str(out)])
    return out


def synth_bed(seed, seconds, out):
    """Smooth cosine-crossfaded ambient chord pad with gentle sub-bass (zero hard chord-switch clicks)."""
    k = zlib.crc32(seed.encode()) % len(CHORDS)
    a, b = CHORDS[k], CHORDS[(k + 1) % len(CHORDS)]
    voice = lambda chord: "+".join(f"sin(2*PI*{f}*t)" for f in chord) + f"+0.45*sin(PI*{chord[0]}*t)"
    w = "0.5*(1+cos(2*PI*t/8))"
    expr = f"0.10*(({w})*({voice(a)})+(1-({w}))*({voice(b)}))*(0.82+0.18*sin(2*PI*0.35*t))"
    return synth(f"aevalsrc={expr}:d={seconds:.2f}:s=48000", "lowpass=f=950,aecho=0.8:0.7:60:0.3,afade=t=in:d=1", out)


def cue_times(times, accent_times=()):
    """A hit on the first frame, a subtle riser into the midpoint turn, a whoosh into other scenes, and pops on callouts. Pure."""
    mid_idx = len(times) // 2 if len(times) >= 4 else -1
    out = [("sfx_hit", 0.0)]
    for idx, (start, _) in enumerate(times[1:], start=1):
        kind = "sfx_riser" if idx == mid_idx else "sfx_whoosh"
        offset = 0.45 if kind == "sfx_riser" else 0.15
        out.append((kind, round(max(start - offset, 0), 3)))
    taken = [at for _, at in out]
    for at in sorted(float(t) for t in accent_times if t and float(t) > 0.4):
        at = round(at, 3)
        if any(abs(at - t) < 0.35 for t in taken):
            continue  # avoid muddying a scene whoosh or another pop
        out.append(("sfx_pop", at))
        taken.append(at)
    return sorted(out, key=lambda x: x[1])


def prepare(c, pid, times, cfg, accent_times=(), mood="", sfx_pack=""):
    """Save this video's music and effect files as artifacts (the Mac renderer downloads them).
    -> (music path or None, [{"at_s", "gain_db", "path"}])"""
    accents = [round(float(t), 3) for t in sorted(accent_times) if float(t) > 0.4]
    key = {"times": [list(t) for t in times], "music": cfg.get("music", True), "sfx": cfg.get("sfx", True)}
    if accents:
        key["accents"] = accents
    if mood:
        key["mood"] = mood
    if sfx_pack:
        key["sfx_pack"] = sfx_pack
    held = held_sound(c, pid, key)
    if held:
        return held
    music, cues = None, []
    with tempfile.TemporaryDirectory() as tmp:
        if cfg.get("music", True):
            src = library_track(pid, mood=mood) or synth_bed(pid, times[-1][1], Path(tmp) / "bed.m4a")
            music, _ = save_artifact(c, pid, "music", f"audio/music-v{{v}}{src.suffix.lower()}", src.read_bytes(), {"source": src.name, **({"mood": mood} if mood else {})})
        if cfg.get("sfx", True):
            paths = {}
            for kind, at in cue_times(times, accents):
                source, filters, gain = SFX[kind]
                if kind not in paths:
                    lib = library_sfx(pid, kind, pack=sfx_pack)
                    if lib:
                        paths[kind], _ = save_artifact(c, pid, kind, f"audio/{kind}-v{{v}}{lib.suffix.lower()}", lib.read_bytes(), {"source": lib.name, "licensed": True})
                    else:
                        wav = synth(source, filters, Path(tmp) / f"{kind}.wav")
                        paths[kind], _ = save_artifact(c, pid, kind, f"audio/{kind}-v{{v}}.wav", wav.read_bytes(), {"source": "synthesised"})
                cues.append({"at_s": at, "gain_db": gain, "path": paths[kind], "kind": kind})
    # always written, so an older render's cues never survive switching effects off
    save_artifact(c, pid, "sfx_cues", "audio/sfx-cues-v{v}.json", [{k: q[k] for k in ("at_s", "kind", "gain_db")} for q in cues], {"key": key})
    return music, cues


def held_sound(c, pid, key):
    """Files to reuse, or None to make new ones: those already made for exactly this timing and these switches (a
    re-claimed Mac job), or cues someone else supplied (no key on them), which are never replaced."""
    try:
        path, meta = latest(c, pid, "sfx_cues")
    except RuntimeError:
        return None
    made = (meta or {}).get("key")
    if made is not None and made != key:
        return None
    try:
        music = latest(c, pid, "music")[0] if key["music"] else None
    except RuntimeError:
        if made is not None:
            return None
        music = None
    try:
        cues = [{**q, "path": latest(c, pid, q["kind"])[0]} for q in json.loads(path.read_text())] if key["sfx"] else []
    except (RuntimeError, OSError, ValueError):
        return None
    return (music, cues) if all(f.is_file() for f in [q["path"] for q in cues] + ([music] if music else [])) else None


def audio_graph(first, narration, music, sfx, total):
    """first: ffmpeg input index of the narration; music and each SFX follow it. Returns a graph ending in [a]."""
    graph = [f"[{first}:a]{narration},{STEREO},apad=whole_dur={total}[voice]"]
    mix, n = ["[voice]"], first + 1
    if music:
        graph[0] = graph[0].replace("[voice]", ",asplit[voice][key]")
        graph.append(f"[{n}:a]loudnorm=I=-24:TP=-3,{STEREO},atrim=0:{total},afade=t=out:st={max(total - 1, 0)}:d=1[bed]")
        graph.append("[bed][key]sidechaincompress=threshold=0.02:ratio=10:attack=20:release=350[ducked]")
        mix.append("[ducked]")
        n += 1
    for i, cue in enumerate(sfx):
        graph.append(f"[{n + i}:a]{STEREO},volume={float(cue['gain_db'])}dB,adelay={round(float(cue['at_s']) * 1000)}:all=1[sfx{i}]")
        mix.append(f"[sfx{i}]")
    graph.append(f"{''.join(mix)}amix=inputs={len(mix)}:duration=first:normalize=0,"
                 f"aresample=192000,alimiter=limit={LIMIT:.3f}:level=disabled:latency=1,aresample=48000[a]")  # 192 kHz: true peak
    return ";".join(graph)
