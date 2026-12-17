"""Chest-up sitting low-poly talking-head presenter overlay for stock-footage renders.

Uses pre-baked transparent Blender RGBA sprites (assets/presenter/<channel>/{idle,blink,talk_mid,talk_open}.png)
synced frame-accurately to Whisper word timestamps via an FFmpeg concat demuxer. Zero GPU needed on emeruth.
"""
from pathlib import Path

ASSETS_DIR = Path(__file__).resolve().parent / "assets" / "presenter"
STATES = ("idle", "blink", "talk_mid", "talk_open")
DEFAULT_CHANNEL = "CH03"


def sprite_dir(channel_id, root=ASSETS_DIR):
    """Return the sprite folder for channel_id, or fallback CH03, or None if sprites aren't installed."""
    root = Path(root)
    for cid in (channel_id, DEFAULT_CHANNEL):
        if not cid:
            continue
        d = root / str(cid)
        if all((d / f"{s}.png").is_file() for s in STATES):
            return d
    return None


def _is_speaking(t_s, spans):
    for s, e in spans:
        if s - 0.03 <= t_s <= e + 0.03:
            return True
    return False


def timeline(words, total_s, step_s=0.10):
    """Run-length encoded [(state, duration_s), ...] synced to spoken words with natural blinking. Pure, unit-tested."""
    spans = []
    for w in words or []:
        s, e = float(w["s"]), float(w["e"])
        if spans and s - spans[-1][1] <= 0.07:
            spans[-1][1] = max(spans[-1][1], e)
        else:
            spans.append([s, e])
    total = max(float(total_s), step_s)
    steps = max(1, int(round(total / step_s)))
    raw = []
    talk_tick = 0
    for i in range(steps):
        t = i * step_s
        blink = 3.20 <= (t % 3.4) <= 3.36
        if _is_speaking(t, spans):
            state = "talk_open" if (talk_tick % 3 == 1) else "talk_mid"
            talk_tick += 1
        elif blink:
            state = "blink"
        else:
            state = "idle"
        if raw and raw[-1][0] == state:
            raw[-1] = (state, round(raw[-1][1] + step_s, 3))
        else:
            raw.append((state, round(step_s, 3)))
    return raw


def write_concat(sdir, words, total_s, out_path):
    """Write an FFmpeg ffconcat file referencing the 4 RGBA PNG states for the duration of the video."""
    entries = timeline(words, total_s)
    lines = ["ffconcat version 1.0"]
    last = None
    for state, dur in entries:
        p = str((Path(sdir) / f"{state}.png").resolve()).replace("'", "'\\''")
        lines.append(f"file '{p}'")
        lines.append(f"duration {dur:.3f}")
        last = p
    if last:
        # FFmpeg concat demuxer requires repeating the final file without a duration so the last frame holds
        lines.append(f"file '{last}'")
    Path(out_path).write_text("\n".join(lines) + "\n")
    return Path(out_path)


def overlay_filter(video_in, presenter_idx, W, H, out_label="vpres", margin_v=420):
    """Overlay sitting chest-up low-poly presenter cleanly in the lower-left safe zone above karaoke captions."""
    size = max(120, int(round(W * 0.36)) // 2 * 2)
    x = max(16, int(round(W * 0.025)))
    # Sit cleanly ~24px above the karaoke caption box regardless of channel/server subtitle_margin_v
    caption_top = H - int(margin_v or 320) - 96
    base_y = max(int(H * 0.32), caption_top - size - 24)
    bob = max(2, int(round(H * 0.0028)))
    return (
        f"[{presenter_idx}:v]scale={size}:{size}:flags=lanczos,format=rgba[pres];"
        f"[{video_in}][pres]overlay=x={x}:y={base_y}+{bob}*sin(2*PI*t/2.8):shortest=1:eof_action=pass[{out_label}]"
    )
