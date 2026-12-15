"""ffmpeg composite: footage + Blender motion overlay + captions, narration + ducked music + SFX."""
import json, re, shutil, subprocess

import render  # backend/worker: shot cutting, caption grouping and ASS styling stay identical to the VM renderer
from render import run
from sound import audio_graph

LUFS, TRUE_PEAK = -14, -1.5
ENCODERS = {
    "libx264": ["-c:v", "libx264", "-preset", "slow", "-crf", "18", "-maxrate", "8M", "-bufsize", "16M"],
    # VideoToolbox has no CRF: a target below the same 8 Mbit/s cap.
    "videotoolbox": ["-c:v", "h264_videotoolbox", "-profile:v", "high", "-b:v", "6M", "-maxrate", "8M", "-bufsize", "16M"],
}


def narration_filter(wav):
    """Two-pass loudnorm: measure first, then apply linearly, which lands on the target far better than one pass."""
    target = f"loudnorm=I={LUFS}:TP={TRUE_PEAK}:LRA=11"
    err = run(["ffmpeg", "-hide_banner", "-nostats", "-i", str(wav), "-af", f"{target}:print_format=json", "-f", "null", "-"]).stderr
    m = json.loads(re.findall(r"\{[^{}]+\}", err)[-1])
    return (f"{target}:linear=true:measured_I={m['input_i']}:measured_TP={m['input_tp']}:measured_LRA={m['input_lra']}"
            f":measured_thresh={m['input_thresh']}:offset={m['target_offset']}")


def composite(work, inputs, files, overlay, fonts_dir, encoder="libx264", backdrop=None):
    """work: job folder (cwd for ffmpeg). files: {"narration", "music", "scene<N>", "sfx<i>"} -> local path.
    overlay: folder of transparent PNG frames, or None. backdrop: folder of full-frame JPEGs that replaces footage."""
    if encoder not in ENCODERS:
        raise ValueError(f"unknown encoder {encoder!r}; choose from {sorted(ENCODERS)}")
    cfg, words = inputs["render"], inputs["words"]
    W, H, fps = cfg["width"], cfg["height"], cfg["fps"]
    times = render.scene_times(inputs["storyboard"]["scenes"], words, inputs["audio_s"])
    total = times[-1][1]

    segments = []
    for scene, (start, end) in [] if backdrop else zip(inputs["storyboard"]["scenes"], times):
        shots = render.encode_shots(files[f"scene{scene['scene']}"], scene["scene"], start, end, [w["s"] for w in words], cfg,
                                    work / f"seg{int(scene['scene']):02d}",
                                    ["-c:v", "libx264", "-preset", "veryfast", "-crf", "14"])  # near-lossless: it is encoded again
        segments += [p.name for p in shots]
    (work / "list.txt").write_text("".join(f"file '{n}'\n" for n in segments))

    timed = [(w["w"], w["s"], w["e"]) for w in words]
    (work / "subs.ass").write_text(render.ass_subtitles(render.caption_groups(timed), inputs["brand"], cfg))
    shutil.copytree(fonts_dir, work / "fonts", dirs_exist_ok=True)  # libass reads these, not the system's

    if backdrop:
        cmd = ["ffmpeg", "-y", "-loglevel", "error", "-framerate", str(fps), "-i", str(backdrop / "%05d.jpg")]
        base = f"[0:v]scale={W}:{H}:flags=lanczos,setsar=1,tpad=stop_mode=clone:stop_duration=1"
    else:
        cmd = ["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", "list.txt"]
        base = "[0:v]setsar=1"
    video, first = base, 1
    if overlay:
        cmd += ["-framerate", str(fps), "-i", str(overlay / "%05d.png")]
        video, first = f"{base}[bg];[bg][1:v]overlay=eof_action=pass:format=auto", 2
    cmd += ["-i", str(files["narration"])]
    if files.get("music"):
        cmd += ["-stream_loop", "-1", "-i", str(files["music"])]
    for i in range(len(inputs["sfx"])):
        cmd += ["-i", str(files[f"sfx{i}"])]
    graph = (f"{video},ass=subs.ass:fontsdir=fonts,format=yuv420p[v];"
             + audio_graph(first, narration_filter(files["narration"]), files.get("music"), inputs["sfx"], total))
    out = work / "final.mp4"
    run(cmd + ["-filter_complex", graph, "-map", "[v]", "-map", "[a]", "-t", f"{total:.3f}", "-r", str(fps), *ENCODERS[encoder],
               "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", out.name],
        timeout=3600, cwd=work)
    return out
