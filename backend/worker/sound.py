"""Music bed and sound effects, used by both renderers.

Tracks you have the rights to go in MUSIC_DIR (default $WORK_DIR/library/music); one is picked per video.
With none there, a soft chord bed is synthesised here, and the effects always are: nothing is downloaded,
so there is no licence to track. `music` / `sfx` set to false in settings.render turn either off.
"""
import json, os, tempfile, zlib
from pathlib import Path

from production import WORK, latest, save_artifact

STEREO = "aresample=48000,aformat=sample_fmts=fltp:channel_layouts=stereo"
LIMIT = 10 ** (-2.0 / 20)   # -2 dBTP: AAC encoding overshoots the limiter slightly
AUDIO = {".mp3", ".m4a", ".wav", ".flac", ".ogg"}
# (lavfi source, filters, gain in the mix)
SFX = {
    "sfx_hit": ("aevalsrc=0.8*sin(2*PI*(110-90*t)*t)*exp(-8*t):d=0.5", "lowpass=f=900", -8),
    "sfx_pop": ("aevalsrc=0.6*sin(2*PI*660*t)*exp(-30*t):d=0.2", "lowpass=f=3000", -12),
    "sfx_whoosh": ("anoisesrc=d=0.35:c=pink:a=0.7:r=48000", "highpass=f=500,lowpass=f=5000,afade=t=in:d=0.2,afade=t=out:st=0.2:d=0.15", -14),
}
CHORDS = [(220.0, 261.63, 329.63), (196.0, 246.94, 293.66), (174.61, 220.0, 261.63), (207.65, 261.63, 311.13)]


def library_track(seed):
    folder = Path(os.environ.get("MUSIC_DIR") or WORK / "library" / "music")
    tracks = sorted(p for p in folder.glob("*") if p.suffix.lower() in AUDIO) if folder.is_dir() else []
    return tracks[zlib.crc32(seed.encode()) % len(tracks)] if tracks else None


def synth(source, filters, out):
    from render import run   # here, not at the top: render imports this module
    run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", source, "-af", filters, "-ac", "2", "-ar", "48000", str(out)])
    return out


def synth_bed(seed, seconds, out):
    """Two chords taking turns every 4 s, slowly pulsing. The video's id picks them, so beds differ."""
    k = zlib.crc32(seed.encode()) % len(CHORDS)
    a, b = CHORDS[k], CHORDS[(k + 1) % len(CHORDS)]
    voice = lambda chord: "+".join(f"sin(2*PI*{f}*t)" for f in chord)
    expr = f"0.12*if(lt(mod(t\\,8)\\,4)\\,{voice(a)}\\,{voice(b)})*(0.75+0.25*sin(2*PI*0.5*t))"
    return synth(f"aevalsrc={expr}:d={seconds:.2f}:s=48000", "lowpass=f=1200,aecho=0.8:0.7:60:0.3,afade=t=in:d=1", out)


def cue_times(times):
    """A hit on the first frame, then a whoosh leading into each new scene. Pure."""
    return [("sfx_hit", 0.0)] + [("sfx_whoosh", round(max(start - 0.15, 0), 3)) for start, _ in times[1:]]


def prepare(c, pid, times, cfg):
    """Save this video's music and effect files as artifacts (the Mac renderer downloads them).
    -> (music path or None, [{"at_s", "gain_db", "path"}])"""
    key = {"times": [list(t) for t in times], "music": cfg.get("music", True), "sfx": cfg.get("sfx", True)}
    held = held_sound(c, pid, key)
    if held:
        return held
    music, cues = None, []
    with tempfile.TemporaryDirectory() as tmp:
        if cfg.get("music", True):
            src = library_track(pid) or synth_bed(pid, times[-1][1], Path(tmp) / "bed.m4a")
            music, _ = save_artifact(c, pid, "music", f"audio/music-v{{v}}{src.suffix.lower()}", src.read_bytes(), {"source": src.name})
        if cfg.get("sfx", True):
            paths = {}
            for kind, at in cue_times(times):
                source, filters, gain = SFX[kind]
                if kind not in paths:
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
