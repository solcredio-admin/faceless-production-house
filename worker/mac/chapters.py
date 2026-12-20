"""Phase 12: an episode is drawn one chapter at a time. A finished chapter is kept, so when chapter 4 fails the next
attempt starts at chapter 4 and not at the beginning."""
import hashlib, json, logging, os, shutil

import render  # backend/worker
from compose import composite, join

log = logging.getLogger("render-worker")


def split(inputs):
    """The render inputs of each chapter, with every time counted from that chapter's start. Pure.
    Chapters meet on whole frames, so their videos join without a gap or a repeated frame."""
    board, words, plan = inputs["storyboard"], inputs["words"], inputs["motion_plan"]
    fps, times = inputs["render"]["fps"], render.scene_times(board["scenes"], inputs["words"], inputs["audio_s"])
    out, k = [], 0
    for n, (_, start, end) in enumerate(render.chapter_spans(board, times)):
        a, b = round(start * fps) / fps, round(end * fps) / fps
        own = [i for i, sc in enumerate(board["scenes"]) if sc["chapter"] == n]
        count = sum(len(board["scenes"][i]["narration"].split()) for i in own)
        at = lambda t: round(min(max(t - a, 0.0), b - a), 4)
        def moved(items):
            return [{**x, "start": at(x["start"]), "end": at(x["end"])} for x in items if a - 1 / fps < x["start"] < b - 1 / fps and at(x["end"]) > at(x["start"])]
        scenes = moved([plan["scenes"][i] for i in own])
        if not scenes:
            continue
        scenes[0]["start"] = 0.0   # snapping can leave a fraction of a frame that no scene covers: Blender would draw the last one there
        text = [{**x, "words": [{**w, "s": at(w["s"]), "e": at(w["e"])} for w in x["words"]]} for x in moved(plan["text"])]
        out.append({**inputs, "spoken_hook": n == 0,
                    "storyboard": {"scenes": [board["scenes"][i] for i in own], "chapter": board["chapters"][n]},
                    "words": [{**w, "s": at(w["s"]), "e": at(w["e"])} for w in words[k:k + count]],
                    "audio_s": round(b - a - 0.4, 4),   # scene_times adds 0.4 s after the last word
                    "motion_plan": {**plan, "duration_s": round(b - a, 4), "scenes": scenes, "text": text,
                                    "counters": moved(plan["counters"]), "callouts": moved(plan["callouts"]), "speech_spans": []}})
        k += count
    return out


def fingerprint(part, encoder):
    """Changes whenever anything this chapter shows changes: its words, scenes, plan, footage, size or colours."""
    own = {sc["scene"] for sc in part["storyboard"]["scenes"]}
    seen = {k: part[k] for k in ("storyboard", "words", "audio_s", "motion_plan", "render", "brand")}
    seen["footage"] = [f for f in part["footage"] if f["scene"] in own]
    return hashlib.sha256(json.dumps([seen, encoder], sort_keys=True).encode()).hexdigest()[:16]


def render_episode(work, inputs, files, fonts_dir, encoder, keep, draw, check):
    """keep: folder of this production's finished chapters. draw(part, folder) -> (overlay, backdrop). check(): raises when the job was taken back."""
    keep.mkdir(parents=True, exist_ok=True)
    parts, done = split(inputs), []
    for n, part in enumerate(parts, 1):
        check()
        kept = keep / f"{n:02d}-{fingerprint(part, encoder)}.mp4"
        if kept.is_file():
            log.info("%s chapter %s/%s: kept from an earlier attempt", inputs["production_id"], n, len(parts))
        else:
            folder = work / f"chapter{n}"
            folder.mkdir()
            overlay, backdrop = draw(part, folder)
            check()
            made = composite(folder, part, files, overlay, fonts_dir, encoder, backdrop, silent=True)
            half = kept.with_suffix(".part")
            shutil.copyfile(made, half)
            os.replace(half, kept)          # a half-written chapter is never mistaken for a finished one
            shutil.rmtree(folder)           # thousands of frames
            log.info("%s chapter %s/%s drawn", inputs["production_id"], n, len(parts))
        done.append(kept)
    return join(work, inputs, files, done, sum(p["motion_plan"]["duration_s"] for p in parts))
