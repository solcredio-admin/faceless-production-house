"""Claude / AGY designs each scene's 3D picture and talking-head direction from the script (local CLI login, no API key).

The reply is data, never code: primitives with positions, sizes, colours and motions, plus dialogue shot/speaker
direction for 3D looks. Everything is clamped here, and blender_scenes.py only draws what is left."""
import json, math, re

import claude_cli

SHAPES = ("box", "sphere", "cylinder", "cone", "ring")
MOTIONS = ("none", "bob", "spin", "grow", "drop", "move", "pulse", "sway")
CAMERAS = ("push-in", "pull-out", "pan-left", "pan-right", "orbit")
EDU_GRAPHICS = ("comparison_bars", "scale_comparison", "timeline", "flow_steps", "route_map")
SPEAKERS = ("A", "B", "both", "none")
SHOTS = ("two_shot", "ots_a", "ots_b", "closeup_a", "closeup_b", "prop_focus")
EMOTIONS = ("curious", "excited", "skeptical", "thinking", "explaining", "surprised")
SETTINGS = ("cozy_room", "clean_studio")
MAX_OBJECTS = 220  # per scene, after copies

_vec = {"type": "array", "items": {"type": "number"}, "minItems": 3, "maxItems": 3}
SCHEMA = {"type": "object", "required": ["scenes"], "properties": {
    "setting": {"enum": list(SETTINGS)},
    "scenes": {"type": "array", "items": {
        "type": "object", "required": ["scene", "shows", "floor", "objects"], "properties": {
            "scene": {"type": "integer"}, "shows": {"type": "string"}, "floor": {"type": "boolean"},
            "camera": {"enum": list(CAMERAS)},
            "speaker": {"enum": list(SPEAKERS)}, "shot": {"enum": list(SHOTS)}, "emotion": {"enum": list(EMOTIONS)},
            "edu_graphics": {"type": "array", "items": {"type": "object", "required": ["kind"], "properties": {
                "kind": {"enum": list(EDU_GRAPHICS)}, "at": _vec, "scale": {"type": "number"},
                "values": {"type": "array", "items": {"type": "number"}},
                "nodes": {"type": "integer"}, "active": {"type": "integer"}, "color": {"type": "string"}}}},
            "objects": {"type": "array", "items": {"type": "object", "required": ["shape", "at", "size", "color"], "properties": {
                "shape": {"enum": list(SHAPES)}, "at": _vec, "size": _vec, "turn": _vec, "color": {"type": "string"},
                "glow": {"type": "boolean"}, "motion": {"enum": list(MOTIONS)}, "speed": {"type": "number"}, "delay": {"type": "number"},
                "axis": {"enum": ["x", "y", "z"]}, "pivot": _vec, "to": _vec,
                "copies": {"type": "integer"}, "step": _vec, "scatter": _vec}}}}}}}}

SYSTEM = """You are a 3D motion designer and director for educational vertical (9:16) explainer videos. For each scene you build one custom animated picture that
clearly teaches and dramatizes what that sentence says, using only primitive shapes. Be specific to the script: the actual things, places,
mechanisms and actions it mentions, composed from several parts each (a ship is a hull, deck, mast and sails; a vault is a box, a round door,
a wheel and bolts). Never a generic backdrop. A recurring hero subject keeps the same colours and proportions across scenes. No text or letters.

Visual storytelling for education:
- You may include structured "edu_graphics" entries on any scene (expanded automatically into animated 3D assemblies):
  - {"kind": "comparison_bars", "values": [0.25, 0.6, 1.0], "active": 2, "at": [0, 0.5, 2.0]} for rising comparison bars.
  - {"kind": "scale_comparison", "values": [0.2, 1.0], "at": [0, 0.5, 2.6]} for side-by-side size contrasts.
  - {"kind": "timeline", "nodes": 4, "active": 2, "at": [0, 0.5, 2.6]} for historical progressions and turning points.
  - {"kind": "flow_steps", "nodes": 3, "active": 2, "at": [0, 0.5, 2.6]} for step-by-step mechanisms or chain reactions.
  - {"kind": "route_map", "at": [0, 0.5, 2.4]} for geographic journeys and route callouts.
- Intentional camera storytelling (shot-director discipline; set "camera" per scene, never repeat the same move mechanically across consecutive beats):
  - "push-in": hook reveals, stakes escalation, and "aha" punchlines.
  - "pull-out": scale shock, zooming from a detail to the full system/world.
  - "pan-right": chronological progression across timelines, flows, and step-by-step chains.
  - "pan-left": contrast, comparison, or historical rewind.
  - "orbit": 3D mechanisms, architecture, and hero objects with depth.
- Depth & silhouette: separate foreground hero (y 0..4), midground props (y 5..7), and secondary context (y 8..14). Make Scene 1 an immediately arresting focal silhouette that pairs cleanly with the opening hook.

Talking-head duo direction (used whenever the brief requests a 3D dialogue stage):
- Two built-in low-poly 3D characters converse across the center table: Speaker A (curious human host at x=-2.45) and Speaker B (expressive companion bot at x=+2.45). Do NOT build the two characters yourself; only build the educational topic props on/above the center table inside x -1.6..1.6, y -0.3..1.4, z 1.5..4.8 so they never collide with the characters.
- Pick a video-level "setting": "cozy_room" (warm lamp-lit desk studio, great for tech/business/stories) or "clean_studio" (crisp white gallery studio, great for science/psychology/mechanisms).
- For every scene pick:
  - "speaker": "A" (host poses hook/question/stakes), "B" (companion explains mechanism/twist/insight), "both" (lively back-and-forth), or "none" (pure prop cutaway). Alternate A and B across scenes so it feels like a dynamic conversation!
  - "shot": vary cinematic cuts across consecutive scenes: "two_shot" (establishing duo + center prop, great for Scene 1 and close), "ots_a" (over B's shoulder onto A), "ots_b" (over A's shoulder onto B), "closeup_a", "closeup_b", or "prop_focus" (dramatic close-up on the center educational prop).
  - "emotion": "curious", "excited", "skeptical", "thinking", "explaining", or "surprised".

Coordinates & 9:16 safe zones: x is right, y is away from the camera, z is up; the floor is at z=0. The camera looks along +y.
When no talking-head stage is active, keep the main focal subject inside x -3.2..3.2, z 1.8..6.8, y -1..5 so bottom captions (z < 1.4) and top UI never block it, and place secondary context at y 7..14.
Objects: "at" is the centre; "size" is full width x, depth y, height z; "turn" is rotation in degrees. box, sphere, cylinder
(upright), cone (point up), ring (a thin hoop lying flat; turn [90,0,0] to face the camera).
Color: "accent", "secondary", "text" (the palette) or "#rrggbb" for real colours that contrast strongly against the background.
Motion: bob; spin (about "axis" through "pivot", default its own centre, so a shared pivot turns a whole assembly or makes an
orbit); grow (rises from its base after "delay" seconds); drop (falls into place after "delay"); move (travels from "at" to
"to" over the scene; give every part of a vehicle the same offset); pulse; sway. speed 1 is gentle. Animate the story, so
something meaningful happens during the scene.
Repeat with "copies" plus "step" (a row) and/or "scatter" (random spread around "at"): coins, crowds, windows, stars.
"floor": false for sky, space or open sea. Use 15 to 60 entries per scene. "shows" is one line saying what the picture is."""


def _num(v, lo, hi, default=0.0):
    return min(max(float(v), lo), hi) if isinstance(v, (int, float)) and math.isfinite(v) else default


def _xyz(v, lo, hi, default=(0.0, 0.0, 0.0)):
    return [_num(x, lo, hi, d) for x, d in zip(v, default)] if isinstance(v, list) and len(v) == 3 else list(default)


def _color(c, default="accent"):
    return c if isinstance(c, str) and (c in ("accent", "secondary", "text") or re.fullmatch(r"#[0-9a-fA-F]{6}", c)) else default


def expand_edu_graphic(spec):
    """Expand a structured educational graphic macro into bounded 3D primitives. Pure, unit-tested."""
    if not isinstance(spec, dict) or spec.get("kind") not in EDU_GRAPHICS:
        return []
    kind = spec["kind"]
    cx, cy, cz = _xyz(spec.get("at"), -10, 10, (0.0, 0.5, 2.4))
    sc = _num(spec.get("scale"), 0.4, 2.0, 1.0)
    col = _color(spec.get("color"), "accent")
    objs = []

    def add(shape, at, size, color=col, motion="grow", delay=0.0, glow=False, turn=(0, 0, 0), to=None):
        item = {
            "shape": shape, "at": list(at), "size": list(size), "turn": list(turn),
            "color": color, "glow": glow, "motion": motion, "axis": "z", "speed": 1.0,
            "delay": round(delay, 2), "pivot": list(at), "to": list(to) if to else list(at),
        }
        objs.append(item)

    if kind == "comparison_bars":
        raw = [max(0.05, float(v)) for v in (spec.get("values") or [0.3, 0.65, 1.0])[:6] if isinstance(v, (int, float))]
        vals = raw or [0.3, 0.65, 1.0]
        mx = max(vals) or 1.0
        n = len(vals)
        active = int(_num(spec.get("active"), 0, n - 1, n - 1))
        span = 2.6 * sc
        bar_w = min(0.55 * sc, span / max(n * 1.4, 1))
        add("box", [cx, cy, cz - 0.1 * sc], [span + 0.6 * sc, 0.35 * sc, 0.12 * sc], color="secondary", motion="none")
        for i, v in enumerate(vals):
            h = (0.35 + 2.1 * (v / mx)) * sc
            x = cx - span / 2 + (span * i / max(n - 1, 1) if n > 1 else 0)
            add("box", [x, cy, cz + h / 2], [bar_w, bar_w, h], color=col if i == active else "secondary",
                motion="grow", delay=0.12 * i, glow=(i == active))
    elif kind == "scale_comparison":
        raw = [max(0.08, float(v)) for v in (spec.get("values") or [0.25, 1.0])[:3] if isinstance(v, (int, float))]
        vals = raw or [0.25, 1.0]
        mx = max(vals) or 1.0
        n = len(vals)
        span = 2.4 * sc
        for i, v in enumerate(vals):
            r = (0.35 + 1.15 * (v / mx)) * sc
            x = cx - span / 2 + (span * i / max(n - 1, 1) if n > 1 else 0)
            add("cylinder", [x, cy, cz - 0.12 * sc], [r * 1.1, r * 1.1, 0.14 * sc], color="secondary", motion="none")
            add("sphere", [x, cy, cz + r * 0.55], [r, r, r], color=col if i == n - 1 else "text",
                motion="grow", delay=0.18 * i, glow=(i == n - 1))
    elif kind == "timeline":
        n = int(_num(spec.get("nodes"), 2, 6, 4))
        active = int(_num(spec.get("active"), 0, n - 1, n - 1))
        span = 3.0 * sc
        add("box", [cx, cy, cz], [span + 0.3 * sc, 0.12 * sc, 0.12 * sc], color="secondary", motion="grow", delay=0.0)
        for i in range(n):
            x = cx - span / 2 + span * i / max(n - 1, 1)
            is_act = i == active
            stem_h = (0.9 if is_act else 0.5) * sc
            add("cylinder", [x, cy, cz + stem_h / 2], [0.09 * sc, 0.09 * sc, stem_h], color="text", motion="grow", delay=0.12 * i)
            add("sphere", [x, cy, cz + stem_h + 0.18 * sc], [0.36 * sc if is_act else 0.24 * sc] * 3,
                color=col if is_act else "secondary", motion="pulse" if is_act else "grow", delay=0.14 * i, glow=is_act)
            if is_act:
                add("ring", [x, cy, cz + stem_h + 0.18 * sc], [0.65 * sc, 0.65 * sc, 0.08 * sc],
                    color=col, motion="spin", delay=0.15 * i, glow=True, turn=(90, 0, 0))
    elif kind == "flow_steps":
        n = int(_num(spec.get("nodes"), 2, 5, 3))
        active = int(_num(spec.get("active"), 0, n - 1, n - 1))
        span = 3.0 * sc
        for i in range(n):
            x = cx - span / 2 + span * i / max(n - 1, 1)
            is_act = i == active
            add("box", [x, cy, cz + 0.15 * i * sc], [0.62 * sc, 0.45 * sc, 0.52 * sc],
                color=col if is_act else "secondary", motion="grow", delay=0.16 * i, glow=is_act)
            if i < n - 1:
                nx = cx - span / 2 + span * (i + 1) / max(n - 1, 1)
                add("cone", [(x + nx) / 2, cy, cz + 0.15 * (i + 0.5) * sc], [0.22 * sc, 0.22 * sc, 0.36 * sc],
                    color="text", motion="grow", delay=0.16 * i + 0.08, turn=(0, 90, 0))
    elif kind == "route_map":
        w, d = 3.0 * sc, 1.8 * sc
        add("box", [cx, cy, cz], [w, d, 0.14 * sc], color="secondary", motion="none", turn=(12, 0, 0))
        start = [cx - 1.0 * sc, cy - 0.2 * sc, cz + 0.35 * sc]
        end = [cx + 1.0 * sc, cy + 0.25 * sc, cz + 0.45 * sc]
        add("cone", start, [0.26 * sc, 0.26 * sc, 0.5 * sc], color="text", motion="drop", delay=0.05, turn=(180, 0, 0))
        add("cone", end, [0.32 * sc, 0.32 * sc, 0.6 * sc], color=col, motion="drop", delay=0.25, glow=True, turn=(180, 0, 0))
        add("sphere", start, [0.24 * sc, 0.24 * sc, 0.24 * sc], color=col, motion="move", delay=0.2, glow=True, to=end)
    return objs


def sanitize(reply, scenes, rng_seed=0, dialogue=False, locked_speakers=None):
    """The reply as one flat, bounded object list per scene. Raises when a scene came back empty.
    locked_speakers: optional {scene_num: 'A'|'B'} from a two-voice script so mouth animation always matches the voice."""
    import random
    rng = random.Random(rng_seed)
    by_number = {s.get("scene"): s for s in reply.get("scenes", []) if isinstance(s, dict)}
    locked = locked_speakers or {}
    default_shots = ("two_shot", "ots_b", "prop_focus", "ots_a", "closeup_b", "two_shot")
    out = []
    for idx, number in enumerate(scenes):
        design, objects = by_number.get(number) or {}, []
        for o in design.get("objects") or []:
            if not isinstance(o, dict) or o.get("shape") not in SHAPES:
                continue
            color = o.get("color") if isinstance(o.get("color"), str) else ""
            base = {"shape": o["shape"], "at": _xyz(o.get("at"), -30, 30), "size": _xyz(o.get("size"), 0.03, 60, (1, 1, 1)),
                    "turn": _xyz(o.get("turn"), -360, 360), "glow": o.get("glow") is True,
                    "color": color if color in ("accent", "secondary", "text") or re.fullmatch(r"#[0-9a-fA-F]{6}", color) else "accent",
                    "motion": o.get("motion") if o.get("motion") in MOTIONS else "none", "axis": o.get("axis") if o.get("axis") in ("x", "y", "z") else "z",
                    "speed": _num(o.get("speed"), -6, 6, 1.0), "delay": _num(o.get("delay"), 0, 5)}
            step, scatter = _xyz(o.get("step"), -10, 10), _xyz(o.get("scatter"), 0, 20)
            for k in range(int(_num(o.get("copies"), 1, 80, 1))):
                if len(objects) >= MAX_OBJECTS:
                    break
                shift = [step[i] * k + rng.uniform(-scatter[i], scatter[i]) for i in range(3)]
                item = dict(base, at=[a + s for a, s in zip(base["at"], shift)], delay=base["delay"] + 0.04 * k)
                item["pivot"] = _xyz(o["pivot"], -30, 30) if "pivot" in o else item["at"]
                item["to"] = [a + s for a, s in zip(_xyz(o["to"], -30, 30), shift)] if "to" in o else item["at"]
                objects.append(item)
        for g in design.get("edu_graphics") or []:
            for item in expand_edu_graphic(g):
                if len(objects) < MAX_OBJECTS:
                    objects.append(item)
        if not objects:
            raise RuntimeError(f"the scene design has nothing to show for scene {number}")
        entry = {"floor": design.get("floor") is not False, "shows": str(design.get("shows", ""))[:200], "objects": objects}
        if design.get("camera") in CAMERAS:
            entry["camera"] = design["camera"]
        if dialogue or number in locked or design.get("speaker") in SPEAKERS or design.get("shot") in SHOTS:
            spk = locked.get(number) or (design.get("speaker") if design.get("speaker") in SPEAKERS else ("A" if idx % 2 == 0 else "B"))
            shot = design.get("shot") if design.get("shot") in SHOTS else None
            if shot is None:
                if idx == 0:
                    shot = "two_shot"
                elif spk == "A":
                    shot = "ots_a" if idx % 2 else "closeup_a"
                elif spk == "B":
                    shot = "ots_b" if idx % 2 else "closeup_b"
                else:
                    shot = default_shots[idx % len(default_shots)]
            entry["speaker"] = spk
            entry["shot"] = shot
            entry["emotion"] = design.get("emotion") if design.get("emotion") in EMOTIONS else "explaining"
        out.append(entry)
    return out


def build_brief(inputs):
    """Build the scene-by-scene user prompt for Claude/AGY, including palette, look rules, dialogue stage, and on-screen beats."""
    plan = inputs["motion_plan"]
    board = inputs["storyboard"]["scenes"]
    look = plan.get("look", "3d")
    partner = plan.get("partner_name") or "Partner"
    brief = [f"Video topic: {plan.get('topic', '')}",
             f"Background colour {plan['palette']['bg']}, accent {plan['palette']['accent']}, secondary {plan['palette']['secondary']}, "
             f"text {plan['palette']['text']}."]
    if look in ("3d", "dialogue"):
        brief.append("Style: clean full-frame 3D educational topic props, mechanisms, and data visuals (no 3D talking-head characters). "
                     "Keep the main focal subject inside x -3.2..3.2, z 1.8..6.8, y -1..5 above the bottom captions.")
    elif look == "marker":
        brief.append("Style: black marker line drawing. Only outlines show, so use at most 20 large, separate objects per scene.")
    elif look in ("flat", "blocks"):
        brief.append("Style: flat colour seen straight on, no shading, so separate overlapping things with contrasting colours.")
    chapter = inputs["storyboard"].get("chapter")
    if chapter:
        brief.append("This is one chapter of a 16:9 episode, so ignore the 9:16 limits: the frame shows x -8..8 and z 0..8. Use the width. Keep the subject "
                     "inside x -6.5..6.5, z 1.2..5.2: titles and numbers appear above it, captions below.")
        brief.append(f"Chapter: {chapter['title']}." + (f" It answers: {chapter['question']}" if chapter.get("question") else "")
                     + (f" Build its pictures around this mental model: {chapter['model']}" if chapter.get("model") else ""))
    counters = plan.get("counters") or []
    callouts = plan.get("callouts") or []
    for b, s in zip(board, plan["scenes"]):
        spk_tag = f" [Speaker {s['speaker']}: {s.get('speaker_name') or ('Host' if s['speaker'] == 'A' else partner)}]" if s.get("speaker") in ("A", "B") else ""
        line = f"Scene {b['scene']} ({s['end'] - s['start']:.1f} s){spk_tag}: {b.get('narration', '')}"
        beats = [f"counter {c.get('prefix', '')}{c['value']}{c.get('suffix', '')}" for c in counters if s["start"] <= c["start"] < s["end"]]
        beats += [f"callout '{c['text']}'" for c in callouts if s["start"] <= c["start"] < s["end"]]
        if beats:
            line += f" [On-screen beats: {', '.join(beats)}]"
        brief.append(line)
    return "\n".join(brief)


def fallback_design(inputs):
    """Deterministic 3D scene design used when both Claude and AGY CLIs are exhausted or unreachable.
    Keeps Mac Blender 3D production running smoothly with varied shots, cameras, and topic-matched edu_graphics."""
    plan = inputs["motion_plan"]
    board = inputs["storyboard"]["scenes"]
    dialogue = False  # 3D talking-head duo disabled for all next videos
    cameras = ("push-in", "orbit", "pan-right", "pull-out", "pan-left")
    shots_a = ("ots_a", "closeup_a", "two_shot")
    shots_b = ("ots_b", "closeup_b", "prop_focus")
    emotions = ("curious", "explaining", "excited", "thinking", "surprised")
    scenes_out = []
    for idx, (b, s) in enumerate(zip(board, plan["scenes"])):
        text = (b.get("narration") or "").lower()
        # Pick the most fitting educational graphic based on narration cues
        if any(k in text for k in ("year", "century", "history", "ago", "first", "then", "19", "20", "timeline")):
            edu = [{"kind": "timeline", "nodes": 4, "active": min(3, idx % 4), "at": [0.0, 0.5, 2.3], "scale": 0.9}]
        elif any(k in text for k in ("percent", "%", "billion", "million", "times", "more", "less", "compare", "faster")):
            edu = [{"kind": "comparison_bars", "values": [0.28, 0.62, 1.0], "active": 2, "at": [0.0, 0.5, 2.1], "scale": 0.9}]
        elif any(k in text for k in ("step", "how", "mechanism", "process", "because", "causes", "leads")):
            edu = [{"kind": "flow_steps", "nodes": 3, "active": idx % 3, "at": [0.0, 0.5, 2.3], "scale": 0.9}]
        elif any(k in text for k in ("earth", "space", "ocean", "distance", "route", "journey", "travel", "map")):
            edu = [{"kind": "route_map", "at": [0.0, 0.5, 2.3], "scale": 0.9}]
        else:
            edu = [{"kind": "scale_comparison", "values": [0.35, 1.0], "at": [0.0, 0.5, 2.3], "scale": 0.9}]

        # Supporting pedestal + animated accent ring so every scene has clear depth and silhouette
        objs = [
            {"shape": "cylinder", "at": [0.0, 0.5, 1.65], "size": [1.8, 1.8, 0.16], "color": "secondary", "motion": "none"},
            {"shape": "ring", "at": [0.0, 0.5, 3.6], "size": [1.2, 1.2, 0.1], "turn": [90, 0, 0], "color": "accent", "glow": True, "motion": "spin", "speed": 0.8},
        ]
        spk = s.get("speaker") if s.get("speaker") in ("A", "B") else ("A" if idx % 2 == 0 else "B")
        shot = "two_shot" if idx == 0 else (shots_a[idx % len(shots_a)] if spk == "A" else shots_b[idx % len(shots_b)])
        entry = {
            "scene": b["scene"],
            "shows": f"Fallback 3D visual for scene {b['scene']}: {edu[0]['kind'].replace('_', ' ')}",
            "floor": True,
            "camera": cameras[idx % len(cameras)],
            "objects": objs,
            "edu_graphics": edu,
        }
        if dialogue:
            entry["speaker"] = spk
            entry["shot"] = shot
            entry["emotion"] = emotions[idx % len(emotions)]
        scenes_out.append(entry)
    return {"setting": plan.get("setting") or "cozy_room", "scenes": scenes_out}


def design(inputs):
    """Fills inputs["motion_plan"]["scenes"] with objects and dialogue direction drawn from the script.
    Falls back to deterministic 3D educational graphics if both Claude and AGY CLIs are exhausted."""
    plan = inputs["motion_plan"]
    board = inputs["storyboard"]["scenes"]
    dialogue = False  # 3D talking-head duo disabled for all next videos
    locked = {s["scene"]: s["speaker"] for s in plan["scenes"] if s.get("speaker") in ("A", "B")}
    try:
        reply_text, usage = claude_cli.complete(None, "claude", [{"role": "system", "content": SYSTEM},
                                                                 {"role": "user", "content": build_brief(inputs)}], schema=SCHEMA)
        reply = json.loads(reply_text)
    except Exception as e:
        import logging
        logging.getLogger("scene-design").warning(
            "Both Claude and AGY CLIs unavailable (%s); using deterministic 3D fallback so production continues",
            str(e)[:200],
        )
        reply = fallback_design(inputs)
        usage = {"provider": "deterministic-fallback", "model": "edu-3d-fallback", "seconds": 0.0,
                 "cost_usd": 0, "input_tokens": 0, "output_tokens": 0}
    if dialogue and not plan.get("setting"):
        plan["setting"] = reply.get("setting") if reply.get("setting") in SETTINGS else "cozy_room"
    for scene, made in zip(plan["scenes"], sanitize(reply, [b["scene"] for b in board], inputs["production_id"], dialogue=dialogue, locked_speakers=locked)):
        scene.update(made)
    return usage
