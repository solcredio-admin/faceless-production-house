"""Motion plan: what the Blender layer draws, built from a style, the storyboard and the word timings.

The VM builds it for remote render jobs. CLI: python motion_plan.py <style-id> storyboard.json words.json <audio_seconds> plan.json
"""
import json, re, sys
from pathlib import Path

import style_registry
from animate import cards, clean, edit_cues, number_value, under_card
from render import scene_times

WIDTH, HEIGHT, FPS = 1080, 1920, 30
# An episode is 16:9: text sits in the upper third, so the picture and the captions stay clear.
WIDE_LAYOUT = {"hook_y": 300, "hook_px": 150, "hook_max_px": 420, "counter_y": 330, "counter_px": 260, "callout_y": 250, "max_line_px": 1500}
# The Host and Agy: titles and numbers stay above the hologram and off their faces.
TALK_LAYOUT = {"hook_y": 420, "hook_max_px": 520, "counter_y": 400, "callout_y": 340}
# One presenter (every other look): words stay in the top band, above the face in each shot of worker/mac/motion/casts.py.
CAST_LAYOUT = {"hook_y": 380, "hook_px": 170, "hook_max_px": 480, "counter_y": 370, "counter_px": 300, "callout_y": 330}
DASHES = re.compile("[—–]")


def build_plan(style_id, board, words, audio_s):
    """board: storyboard JSON. words: [{w, s, e}] as the subtitles stage writes them."""
    style = style_registry.load(style_id)
    scenes = board["scenes"]
    bounds = scene_times(scenes, words, audio_s)
    moves = style.get("camera_moves", ["static"])
    out_scenes = [{
        "scene": sc["scene"], "start": a, "end": b, "camera": moves[i % len(moves)],
        # the transition that leads INTO this scene
        "transition": "cut" if not i else sc["transition"] if "motion" in sc
        else style["transitions"][(i - 1) % len(style["transitions"])],
        **({"speaker": sc["speaker"]} if sc.get("speaker") in ("A", "B", "both", "none") else {}),
        **({"speaker_name": sc["speaker_name"]} if sc.get("speaker_name") else {}),
    } for i, (sc, (a, b)) in enumerate(zip(scenes, bounds))]

    first_end = next((i for i, w in enumerate(words) if re.search(r"[.!?]$", w["w"])), min(len(words) - 1, 12))
    hook = words[:first_end + 1]
    anim = "pop-in" if {"pop-in", "label-pop"} & set(style["text_animations"]) else "fade-up"
    text = [{"start": hook[0]["s"], "end": round(min(bounds[0][1], hook[-1]["e"] + 0.8), 3), "animation": anim,
             "words": [{"w": clean(w["w"].upper()), "s": w["s"], "e": w["e"]} for w in hook]}]
    shown = cards(board, bounds)
    busy = 0.0 if board.get("hook_card") else text[0]["end"]
    text = ([] if board.get("hook_card") else text) + [
        {"start": a, "end": b, "animation": anim, "words": [{"w": clean(w.upper()), "s": s, "e": e} for w, s, e in ws]} for a, b, ws in shown]

    counters, callouts, k = [], [], 0
    for sc, (_, scene_end) in zip(scenes, bounds):
        n = len(sc["narration"].split())
        spoken, k = words[k:k + n], k + n
        if "motion" in sc:
            found = edit_cues(sc)
        else:
            keys = {x.lower().strip(".,;:!?") for x in sc.get("highlight_words", [])}
            found = [(w["s"], number_value(w["w"]), w["w"]) for w in spoken
                     if number_value(w["w"]) or (len(w["w"]) > 3 and w["w"].lower().strip(".,;:!?'’s") in keys)]
        for at, num, w in found:
            if at < busy or under_card(at, shown):
                continue  # one graphic at a time
            if num:
                value, suffix, dollar = num
                busy = round(at + 2.2, 3)
                counters.append({"start": at, "end": round(min(busy, audio_s), 3), "value": value,
                                 "decimals": 1 if value % 1 else 0, "prefix": "$" if dollar else "", "suffix": suffix})
            else:
                busy = round(at + 1.8, 3)
                callouts.append({"start": at, "end": round(min(at + 1.6, scene_end), 3), "text": clean(w.strip(".,;:!?").upper())})
    speech_spans = []
    for w in words:
        s, e = round(float(w["s"]), 2), round(float(w["e"]), 2)
        if speech_spans and s - speech_spans[-1][1] <= 0.08:
            speech_spans[-1][1] = max(speech_spans[-1][1], e)
        else:
            speech_spans.append([s, e])
    wide = bool(board.get("chapters"))
    plan = {"version": 1, "style": style_id, "look": style.get("look", "3d"), "width": HEIGHT if wide else WIDTH, "height": WIDTH if wide else HEIGHT, "fps": FPS,
            "layout": WIDE_LAYOUT if wide else TALK_LAYOUT if style.get("look") == "dialogue" else CAST_LAYOUT,
            "duration_s": round(audio_s, 3), "engine": style["render_engine"], "palette": style["palette"],
            "fonts": style["fonts"], "block_highlight": "block-highlight" in style["text_animations"],
            "speech_spans": speech_spans,
            "scenes": out_scenes, "text": text, "counters": counters, "callouts": callouts}
    validate(plan)
    return plan


def validate(plan):
    """A plan may be written by hand, so the renderer checks it again."""
    if (plan.get("version"), plan.get("fps")) != (1, FPS) or (plan.get("width"), plan.get("height")) not in ((WIDTH, HEIGHT), (HEIGHT, WIDTH)):
        raise ValueError("plan must be version 1, 1080x1920 or 1920x1080, 30 fps")
    if not 0 < plan["duration_s"] <= 900:
        raise ValueError(f"duration_s out of range: {plan['duration_s']}")
    if plan["engine"] not in ("eevee", "cycles"):
        raise ValueError(f"unknown engine {plan['engine']!r}")
    for key in ("bg", "text", "accent", "secondary"):
        if not re.fullmatch(r"#[0-9a-fA-F]{6}", plan["palette"][key]):
            raise ValueError(f"bad palette colour {key}")
    for item in [*plan["scenes"], *plan["text"], *plan["counters"], *plan["callouts"]]:
        if not item["end"] > item["start"] >= 0:
            raise ValueError(f"bad timing: {item}")
    shown = [w["w"] for t in plan["text"] for w in t["words"]] + [c["text"] for c in plan["callouts"]]
    shown += [c["prefix"] + c["suffix"] for c in plan["counters"]]
    if any(DASHES.search(s) for s in shown):
        raise ValueError("em or en dash in on-screen text")


if __name__ == "__main__":
    if len(sys.argv) != 6:
        sys.exit(__doc__)
    style_id, board, words, audio_s, out = sys.argv[1:]
    plan = build_plan(style_id, json.loads(Path(board).read_text()), json.loads(Path(words).read_text()), float(audio_s))
    Path(out).write_text(json.dumps(plan, indent=2))
    print(out)
