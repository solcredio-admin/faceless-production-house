"""Render a motion plan to a transparent PNG sequence (default) or ProRes 4444, plus manifest.json.

CLI: python render_motion.py plan.json out_dir [--mov]

Pinned Blender version: config.json. Fonts: <repo>/fonts, or FPHOUSE_FONTS_DIR (for example a mounted NAS folder
with the same fonts.json). System fonts are never used.
"""
import argparse, hashlib, json, os, subprocess, sys, tempfile, time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[2] / "backend" / "worker"))
from motion_plan import validate

CONFIG = json.loads((HERE / "config.json").read_text())


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def blender_path():
    """The Blender binary, only if its version is exactly the pinned one."""
    exe = os.environ.get("BLENDER") or CONFIG["blender"]
    want = CONFIG["blender_version"]
    try:
        out = subprocess.run([exe, "--version"], capture_output=True, text=True, timeout=120, check=True).stdout
    except (OSError, subprocess.SubprocessError) as e:
        raise RuntimeError(f"cannot run Blender at {exe}: {e}") from e
    found = next((l.split()[1] for l in out.splitlines() if l.startswith("Blender ")), "unknown")
    if found != want:
        raise RuntimeError(f"BLENDER VERSION MISMATCH: {exe} is {found}, config.json pins {want}")
    return exe


def font_files(families):
    """Family name to file path, only for fonts listed with a license and an unchanged checksum."""
    folder = Path(os.environ.get("FPHOUSE_FONTS_DIR") or HERE.parents[2] / "fonts")
    listed = json.loads((folder / "fonts.json").read_text())
    out = {}
    for family in set(families):
        entry = listed.get(family)
        if not entry:
            raise RuntimeError(f"font {family!r} is not listed in {folder / 'fonts.json'}")
        if not (folder / entry["license_file"]).is_file():
            raise RuntimeError(f"font {family!r}: license file {entry['license_file']} is missing")
        path = folder / entry["file"]
        if not path.is_file() or sha256(path) != entry["sha256"]:
            raise RuntimeError(f"font {family!r}: {path} is missing or does not match its checksum")
        out[family] = str(path)
    return out


def check_png(path, want):
    head = path.read_bytes()[:26]
    size = (int.from_bytes(head[16:20], "big"), int.from_bytes(head[20:24], "big"))
    if head[:8] != b"\x89PNG\r\n\x1a\n" or size != want or head[25] != 6:
        raise RuntimeError(f"{path.name} is not a {want[0]}x{want[1]} RGBA PNG")


def render_backdrop(plan, out_dir, only=None, scale=None):
    """Full-frame 3D frames (JPEG) behind the motion layer. Returns the frames folder.
    Rendered at CONFIG backdrop scale and enlarged by ffmpeg: soft shapes lose little and frames cost far less."""
    validate(plan)
    frames_dir = Path(out_dir).resolve()
    frames_dir.mkdir(parents=True)
    exe = blender_path()
    with tempfile.TemporaryDirectory() as tmp:
        job = Path(tmp) / "job.json"
        job.write_text(json.dumps({"plan": plan, "frames_dir": str(frames_dir), "only": only,
                                   "samples": CONFIG["backdrop"]["samples"], "scale": scale or CONFIG["backdrop"]["scale"]}))
        log = Path(tmp) / "blender.log"
        with log.open("w") as fh:
            p = subprocess.run([exe, "--background", "--factory-startup", "--python-exit-code", "1",
                                "--python", str(HERE / "blender_scenes.py"), "--", str(job)], stdout=fh, stderr=subprocess.STDOUT, timeout=5400)
        want = len(only) if only else round(plan["duration_s"] * plan["fps"])
        made = len(list(frames_dir.glob("*.jpg")))
        if p.returncode != 0 or made != want:
            raise RuntimeError(f"Blender backdrop failed (exit {p.returncode}, {made}/{want} frames)\n{log.read_text()[-1500:]}")
    return frames_dir


def render(plan, out_dir, mov=False):
    validate(plan)
    out = Path(out_dir).resolve()
    if out.exists() and any(out.iterdir()):
        raise RuntimeError(f"output folder {out} is not empty")
    exe, fonts = blender_path(), font_files(plan["fonts"].values())
    frames_dir = out / "frames"
    frames_dir.mkdir(parents=True)
    started = time.perf_counter()
    with tempfile.TemporaryDirectory() as tmp:
        job, stats_file = Path(tmp) / "job.json", Path(tmp) / "stats.json"
        job.write_text(json.dumps({"plan": plan, "fonts": fonts, "samples": CONFIG["samples"],
                                   "frames_dir": str(frames_dir), "stats": str(stats_file)}))
        log = out / "blender.log"
        with log.open("w") as fh:
            p = subprocess.run([exe, "--background", "--factory-startup", "--python-exit-code", "1",
                                "--python", str(HERE / "blender_render.py"), "--", str(job)], stdout=fh, stderr=subprocess.STDOUT, timeout=3600)
        if p.returncode != 0 or not stats_file.is_file():
            raise RuntimeError(f"Blender failed (exit {p.returncode}); see {log}\n{log.read_text()[-1500:]}")
        stats = json.loads(stats_file.read_text())

    count = round(plan["duration_s"] * plan["fps"])
    frames = []
    for n in range(1, count + 1):
        png = frames_dir / f"{n:05d}.png"
        check_png(png, (plan["width"], plan["height"]))
        frames.append({"frame": n, "time_s": round((n - 1) / plan["fps"], 4), "file": f"frames/{png.name}", "sha256": sha256(png)})
    video = None
    if mov:
        video = out / "motion.mov"
        subprocess.run(["ffmpeg", "-loglevel", "error", "-framerate", str(plan["fps"]), "-i", str(frames_dir / "%05d.png"),
                        "-c:v", "prores_ks", "-profile:v", "4444", "-pix_fmt", "yuva444p10le", str(video)], check=True, timeout=1800)
        found = subprocess.run(["ffprobe", "-v", "error", "-count_frames", "-select_streams", "v:0", "-show_entries",
                                "stream=nb_read_frames", "-of", "csv=p=0", str(video)], capture_output=True, text=True, check=True).stdout
        if int(found.strip().rstrip(",")) != count:
            raise RuntimeError(f"{video.name} has {found.strip()} frames, expected {count}")
        for f in frames:  # the .mov replaces the sequence; checksums describe the source frames
            (out / f.pop("file")).unlink()
        frames_dir.rmdir()
    manifest = {"plan_sha256": hashlib.sha256(json.dumps(plan, sort_keys=True).encode()).hexdigest(),
                "blender_version": CONFIG["blender_version"], "engine": plan["engine"],
                "width": plan["width"], "height": plan["height"], "fps": plan["fps"], "frame_count": count,
                "format": "prores4444" if mov else "png-sequence", "video": video.name if video else None,
                "frames_rendered": stats["rendered"], "frames_reused": stats["reused"],
                "render_seconds": stats["render_seconds"], "total_seconds": round(time.perf_counter() - started, 3),
                "frames": frames}
    (out / "manifest.json").write_text(json.dumps(manifest, indent=1))
    return manifest


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("plan")
    ap.add_argument("out_dir")
    ap.add_argument("--mov", action="store_true", help="ProRes 4444 .mov instead of a PNG sequence")
    a = ap.parse_args()
    try:
        m = render(json.loads(Path(a.plan).read_text()), a.out_dir, a.mov)
    except (RuntimeError, ValueError) as e:
        sys.exit(f"ERROR: {e}")
    print(f"{m['frame_count']} frames, {m['total_seconds']} s: {a.out_dir}")
