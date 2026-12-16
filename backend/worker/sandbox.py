"""ffprobe/ffmpeg on untrusted uploads, in a container with no network (compose service `sandbox`).

The worker and the sandbox share only SANDBOX_DIR. The worker puts `input` in a job folder and writes request.json;
the sandbox runs its own fixed commands (the request carries no command or path) and writes response.json.
SANDBOX_INLINE=1 runs the same code in-process, for tests and a Mac without Docker.

CLI (the sandbox container): python sandbox.py
"""
import json, os, re, subprocess, time
from pathlib import Path

DIR = Path(os.environ.get("SANDBOX_DIR", "/work/sandbox"))
# Inputs may only be plain MP4/MOV files: no playlists, no URLs, nothing that makes ffmpeg open a second file.
SAFE_IN = ["-protocol_whitelist", "file", "-f", "mov"]
W, H, FPS = 1080, 1920, 30
LOUDNORM = "loudnorm=I=-14:TP=-1.5:LRA=11"


class Rejected(RuntimeError):
    """The file itself is unusable (corrupt, no audio, no duration): retrying cannot help."""


def run(cmd, timeout):
    p = subprocess.run(cmd, capture_output=True, text=True, errors="replace", timeout=timeout)
    if p.returncode:
        raise Rejected(f"corrupt or unreadable file: {p.stderr.strip()[-300:]}")
    return p


def ingest(folder, max_seconds, landscape=False):
    src = folder / "input"
    probe = json.loads(run(["ffprobe", "-v", "error", *SAFE_IN, "-show_streams", "-show_format", "-of", "json", str(src)], 60).stdout)
    video = next((s for s in probe["streams"] if s["codec_type"] == "video"), None)
    if not video:
        raise Rejected("corrupt file: no video stream")
    if not any(s["codec_type"] == "audio" for s in probe["streams"]):
        raise Rejected("no audio track")
    duration = float(probe.get("format", {}).get("duration") or 0)
    if duration <= 0.5:
        raise Rejected("zero duration")
    if duration > max_seconds:
        raise Rejected(f"too long: {duration:.0f} s, the limit is {max_seconds} s")
    turned = any(abs(int(d.get("rotation", 0))) % 180 == 90 for d in video.get("side_data_list", []))
    width, height = (video["height"], video["width"]) if turned else (video["width"], video["height"])
    # A clean, constant-frame-rate copy: every later step reads this, never the upload.
    fit = (f"scale={H}:{W}:force_original_aspect_ratio=decrease,pad={H}:{W}:(ow-iw)/2:(oh-ih)/2" if landscape
           else f"scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H}")
    run(["ffmpeg", "-y", "-loglevel", "error", *SAFE_IN, "-i", str(src), "-map", "0:v:0", "-map", "0:a:0", "-t", str(max_seconds),
         "-vf", f"{fit},fps={FPS},setsar=1,format=yuv420p",
         "-af", f"{LOUDNORM},aresample=48000", "-c:v", "libx264", "-preset", "veryfast", "-crf", "18", "-maxrate", "12M",
         "-bufsize", "24M", "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", str(folder / "clean.mp4")], 1500)
    run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(folder / "clean.mp4"), "-vn", "-ac", "1", "-ar", "16000", str(folder / "audio.wav")], 300)
    err = run(["ffmpeg", "-hide_banner", "-nostats", "-i", str(folder / "audio.wav"), "-af", "silencedetect=noise=-35dB:d=0.6",
               "-f", "null", "-"], 300).stderr
    starts = [float(x) for x in re.findall(r"silence_start: (-?[\d.]+)", err)]
    ends = [float(x) for x in re.findall(r"silence_end: ([\d.]+)", err)]
    silences = [[round(max(s, 0), 3), round(e, 3)] for s, e in zip(starts, ends + [duration] * (len(starts) - len(ends)))]
    return {"duration_s": round(duration, 3), "source_width": width, "source_height": height, "silences": silences}


MAX_REFERENCE_S = 150   # the analysis holds every frame in memory (about 3 MB per second); sized for the sandbox's 2 GB limit
CONTAINERS = {"mov,mp4,m4a,3gp,3g2,mj2", "matroska,webm"}   # formats that never name a second file


def _plain(o):
    return o.item() if hasattr(o, "item") else list(o) if isinstance(o, (set, tuple)) else str(o)


def style_analysis(folder):
    """Numbers about a reference video (scripts/style_from_reference.py). The video never leaves this folder."""
    src = folder / "input"
    probe = json.loads(run(["ffprobe", "-v", "error", "-protocol_whitelist", "file", "-show_format", "-of", "json", str(src)], 60).stdout)
    if probe["format"]["format_name"] not in CONTAINERS:
        raise Rejected(f"unsupported container {probe['format']['format_name']}")
    if float(probe["format"].get("duration") or 0) > MAX_REFERENCE_S:
        raise Rejected(f"too long: the reference can be at most {MAX_REFERENCE_S} s")
    import style_from_reference as sfr
    return {"analysis": json.loads(json.dumps(sfr.analyse(src, folder), default=_plain))}


def handle(folder):
    """Run one request. Errors become part of the response: the sandbox itself never dies on a bad file."""
    try:
        req = json.loads((folder / "request.json").read_text())
        if req.get("op") == "style_analysis":
            return {"ok": True, **style_analysis(folder)}
        return {"ok": True, **ingest(folder, int(req["max_seconds"]), req.get("landscape") is True)}
    except Exception as e:
        return {"ok": False, "error": str(e)[:600]}


def call(folder, max_seconds, wait_s=1800, landscape=False, op="ingest"):
    """Worker side: ask for `folder`/input to be ingested and wait for the answer."""
    (folder / "response.json").unlink(missing_ok=True)
    (folder / "request.json").write_text(json.dumps({"max_seconds": max_seconds, "landscape": landscape, "op": op}))
    if os.environ.get("SANDBOX_INLINE") == "1":
        answer = handle(folder)
    else:
        deadline = time.time() + wait_s
        while not (folder / "response.json").exists():
            if time.time() > deadline:
                raise RuntimeError("the sandbox did not answer; is the `sandbox` service running?")
            time.sleep(1)
        answer = json.loads((folder / "response.json").read_text())
    if not answer.pop("ok"):
        raise Rejected(answer["error"])
    return answer


def serve():
    while True:
        for req in sorted(DIR.glob("*/request.json")):
            folder = req.parent
            if not (folder / "response.json").exists():
                (folder / "response.tmp").write_text(json.dumps(handle(folder)))
                os.replace(folder / "response.tmp", folder / "response.json")
        time.sleep(1)


if __name__ == "__main__":
    serve()
