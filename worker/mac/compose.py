"""ffmpeg composite: footage + Blender motion overlay + captions, narration + ducked music + SFX."""
import json, re, shutil, subprocess

import render  # backend/worker: footage filter, caption grouping and ASS styling stay identical to the VM renderer
from render import run

LUFS, TRUE_PEAK = -14, -1.5
LIMIT = 10 ** ((TRUE_PEAK - 0.5) / 20)  # 0.5 dB of headroom: AAC encoding overshoots the limiter slightly
ENCODERS = {
    "libx264": ["-c:v", "libx264", "-preset", "slow", "-crf", "18", "-maxrate", "8M", "-bufsize", "16M"],
    # VideoToolbox has no CRF: a target below the same 8 Mbit/s cap.
    "videotoolbox": ["-c:v", "h264_videotoolbox", "-profile:v", "high", "-b:v", "6M", "-maxrate", "8M", "-bufsize", "16M"],
}
STEREO = "aresample=48000,aformat=sample_fmts=fltp:channel_layouts=stereo"


def narration_filter(wav):
    """Two-pass loudnorm: measure first, then apply linearly, which lands on the target far better than one pass."""
    target = f"loudnorm=I={LUFS}:TP={TRUE_PEAK}:LRA=11"
    err = run(["ffmpeg", "-hide_banner", "-nostats", "-i", str(wav), "-af", f"{target}:print_format=json", "-f", "null", "-"]).stderr
    m = json.loads(re.findall(r"\{[^{}]+\}", err)[-1])
    return (f"{target}:linear=true:measured_I={m['input_i']}:measured_TP={m['input_tp']}:measured_LRA={m['input_lra']}"
            f":measured_thresh={m['input_thresh']}:offset={m['target_offset']}")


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
        clip, name = files[f"scene{scene['scene']}"], f"seg{int(scene['scene']):02d}.mp4"
        run(["ffmpeg", "-y", "-loglevel", "error", "-stream_loop", "-1", "-i", str(clip),
             "-frames:v", str(max(1, round((end - start) * fps))), "-an", "-vf", render.footage_filter(clip, scene["scene"], W, H, fps),
             "-c:v", "libx264", "-preset", "veryfast", "-crf", "14", str(work / name)])  # near-lossless: it is encoded again
        segments.append(name)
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
