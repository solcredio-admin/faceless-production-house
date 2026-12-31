"""Claude / AGY designs each scene's 3D picture from the script (local CLI login, no API key). For a two-voice script it also
directs the Host and Agy: beats that start on a spoken word, each with a shot, an emotion and what both of them do.

The reply is data, never code: primitives with positions, sizes, colours and motions, plus names from fixed lists. Everything is clamped here, and blender_scenes.py only draws what is left."""
import copy, json, math, re

import claude_cli

SHAPES = ("box", "sphere", "cylinder", "cone", "ring")
MOTIONS = ("none", "bob", "spin", "grow", "drop", "move", "pulse", "sway")
CAMERAS = ("push-in", "pull-out", "pan-left", "pan-right", "orbit")
EDU_GRAPHICS = ("comparison_bars", "scale_comparison", "timeline", "flow_steps", "route_map")
SHOTS = ("two_shot", "ots_a", "ots_b", "closeup_a", "closeup_b", "low_b", "prop_focus", "insert")
EMOTIONS = ("curious", "excited", "skeptical", "thinking", "explaining", "surprised", "worried", "ominous")
GESTURES = ("idle", "talk", "point_up", "point_prop", "look_prop", "shrug", "lean_in", "facepalm", "wave", "nod", "shake_head", "think",
            "throw_hands", "recoil", "loom", "spin")
MOODS = ("warm", "tense", "dread")
MAX_BEATS, MIN_BEAT_S = 5, 0.9
MAX_OBJECTS = 220  # per scene, after copies

_vec = {"type": "array", "items": {"type": "number"}, "minItems": 3, "maxItems": 3}
SCHEMA = {"type": "object", "required": ["scenes"], "properties": {
    "scenes": {"type": "array", "items": {
        "type": "object", "required": ["scene", "shows", "floor", "objects"], "properties": {
            "scene": {"type": "integer"}, "shows": {"type": "string"}, "floor": {"type": "boolean"},
            "camera": {"enum": list(CAMERAS)},
            "edu_graphics": {"type": "array", "items": {"type": "object", "required": ["kind"], "properties": {
                "kind": {"enum": list(EDU_GRAPHICS)}, "at": _vec, "scale": {"type": "number"},
                "values": {"type": "array", "items": {"type": "number"}},
                "nodes": {"type": "integer"}, "active": {"type": "integer"}, "color": {"type": "string"}}}},
            "objects": {"type": "array", "items": {"type": "object", "required": ["shape", "at", "size", "color"], "properties": {
                "shape": {"enum": list(SHAPES)}, "at": _vec, "size": _vec, "turn": _vec, "color": {"type": "string"},
                "glow": {"type": "boolean"}, "motion": {"enum": list(MOTIONS)}, "speed": {"type": "number"}, "delay": {"type": "number"},
                "axis": {"enum": ["x", "y", "z"]}, "pivot": _vec, "to": _vec,
                "copies": {"type": "integer"}, "step": _vec, "scatter": _vec}}}}}}}}

DIALOGUE_SCHEMA = copy.deepcopy(SCHEMA)
_scene = DIALOGUE_SCHEMA["properties"]["scenes"]["items"]
_scene["required"] += ["mood", "beats"]
_scene["properties"].update({
    "mood": {"enum": list(MOODS)},
    "beats": {"type": "array", "minItems": 1, "maxItems": MAX_BEATS, "items": {
        "type": "object", "required": ["on", "shot", "emotion", "gesture", "reaction"], "properties": {
            "on": {"type": "string"}, "shot": {"enum": list(SHOTS)}, "emotion": {"enum": list(EMOTIONS)},
            "gesture": {"enum": list(GESTURES)}, "reaction": {"enum": list(GESTURES)}}}}})
_scene["properties"]["objects"]["items"]["properties"]["on"] = {"type": "string"}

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

Coordinates & 9:16 safe zones: x is right, y is away from the camera, z is up; the floor is at z=0. The camera looks along +y.
Keep the main focal subject inside x -3.2..3.2, z 1.8..6.8, y -1..5 so bottom captions (z < 1.4) and top UI never block it, and place secondary context at y 7..14.
Fill that space: together the main subject's parts span at least 5 units of width and 4 of height in every scene. Phones are small, so a few big
bold parts beat many tiny ones. Things stand on the floor or fill the air; never shrink them onto a small table, tray or floating platform.
Objects: "at" is the centre; "size" is full width x, depth y, height z; "turn" is rotation in degrees. box, sphere, cylinder
(upright), cone (point up), ring (a thin hoop lying flat; turn [90,0,0] to face the camera).
Color: "accent", "secondary", "text" (the palette) or "#rrggbb" for real colours that contrast strongly against the background.
Motion: bob; spin (about "axis" through "pivot", default its own centre, so a shared pivot turns a whole assembly or makes an
orbit); grow (rises from its base after "delay" seconds); drop (falls into place after "delay"); move (travels from "at" to
"to" over the scene; give every part of a vehicle the same offset); pulse; sway. speed 1 is gentle. Animate the story, so
something meaningful happens during the scene.
Repeat with "copies" plus "step" (a row) and/or "scatter" (random spread around "at"): coins, crowds, windows, stars.
"floor": false for sky, space or open sea. Use 15 to 60 entries per scene. "shows" is one line saying what the picture is."""

DIALOGUE_SYSTEM = SYSTEM + """

THIS VIDEO IS A CONVERSATION, and you direct it as an animated short film. The Host (a low-poly guy in an armchair, left) talks with Agy
(a hovering dark screen with a glowing four-colour arch, right) in a lamp-lit night room. They, the room and their looks are already built:
never build people, robots, furniture or walls. Your objects are the TOPIC'S picture. It floats between them as a hologram, and an "insert"
shot cuts to it full frame. So design it as one clear, bold, centred model with nothing behind it: every object inside x -3.2..3.2, y -1..5,
z 0.5..6.8. Skip background layers.

First read the whole script and plan the arc: hook, build-up, the unsettling turn, payoff. Then give every scene:
- "mood": the room's light. "warm" (lamp on), "tense" (dimmed), "dread" (nearly dark, Agy's glow takes over). Follow the arc and save dread for the turn.
- "beats": 2 to 4 per scene (1 if it is under 2 s). A beat starts when its "on" word is spoken: copy one word exactly from that scene's
  narration, in spoken order; the first beat starts with the scene. Each beat is a camera cut plus acting, at least 1 second long:
  - "shot": two_shot (both plus the hologram), ots_a / closeup_a (Host), ots_b / closeup_b (Agy), low_b (looking up at Agy, menacing),
    prop_focus (hologram with both reacting), insert (the picture full frame, no characters).
  - "gesture" is what the scene's speaker does, "reaction" what the listener does at the same moment: idle, talk, point_up, point_prop (at the
    hologram), look_prop, shrug, lean_in, facepalm, wave, nod, shake_head, think, throw_hands, recoil, loom (Agy rises and tips over the Host),
    spin (Agy whirls once).
  - "emotion": the Host's face, whether he is speaking or listening.
- Objects may carry "on" too: a spoken word at which that part appears, so the picture builds up as it is explained.

Directing rules: open the video on two_shot or a close-up with an instant gesture, never on idle. Cut to the listener for a reaction at the
strongest line. Use insert for the one moment a scene really explains something, at most once per scene and never as its first beat
in scene 1. Do not repeat a shot in two beats running. Match gestures to the words ("three" is point_up, "I don't know" is shrug, a scary fact is
recoil for the listener). The acting must be readable with the sound off."""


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


def _plain(word):
    return re.sub(r"[^a-z0-9]", "", str(word).lower())


def spoken_words(board, plan_scenes, words):
    """Per scene, [(plain word, seconds into the scene)] from the subtitle timings (scenes are read in order, as in motion_plan)."""
    out, k = [], 0
    for b, s in zip(board, plan_scenes):
        n = len(b.get("narration", "").split())
        out.append([(_plain(w["w"]), max(w["s"] - s["start"], 0.0)) for w in words[k:k + n]])
        k += n
    return out


def _said_at(word, spoken, after=0.0):
    want = _plain(word)
    return next((t for w, t in spoken if want and w == want and t >= after), None)


def make_beats(raw, speaker, spoken, length):
    """The scene's beats with times in seconds: known names only, in order, at least MIN_BEAT_S long, never twice the same shot running."""
    face, other = ("a", "b") if speaker == "A" else ("b", "a")
    spare = ("two_shot", f"ots_{face}", f"closeup_{face}", f"closeup_{other}")
    raw = [b for b in raw if isinstance(b, dict)][:MAX_BEATS] if isinstance(raw, list) else []
    raw = raw or [{"shot": f"ots_{face}"}, {"shot": f"closeup_{face}"}]  # a scene never plays as one still shot
    beats = []
    for i, b in enumerate(raw):
        last = beats[-1]["t"] if beats else 0.0
        t = 0.0 if not beats else _said_at(b.get("on"), spoken, last)
        if t is None:  # not a word of this scene: spread the beats out
            t = length * i / len(raw)
        if beats and (t < last + MIN_BEAT_S or t > length - MIN_BEAT_S):
            continue
        shot = b.get("shot") if b.get("shot") in SHOTS else f"ots_{face}"
        if beats and shot == beats[-1]["shot"]:
            shot = next(x for x in spare if x != shot)
        beats.append({"t": round(t, 3), "shot": shot, "emotion": b.get("emotion") if b.get("emotion") in EMOTIONS else "explaining",
                      "gesture": b.get("gesture") if b.get("gesture") in GESTURES else "talk",
                      "reaction": b.get("reaction") if b.get("reaction") in GESTURES else "idle"})
    return beats


def _in_hologram(o):
    """Keeps one object inside the picture's own space, so nothing grows through the Host, Agy or the walls."""
    box = ((-3.6, 3.6), (-1.5, 5.5), (0.1, 7.4))
    for key in ("at", "to", "pivot"):
        o[key] = [min(max(v, lo), hi) for v, (lo, hi) in zip(o[key], box)]
    o["size"] = [min(v, 7.0) for v in o["size"]]
    return o


def sanitize(reply, scenes, rng_seed=0, dialogue=None):
    """The reply as one flat, bounded object list per scene. Raises when a scene came back empty.
    dialogue: for a two-voice script, one {"speaker": "A"|"B", "spoken": [(word, s)], "length": s} per scene."""
    import random
    rng = random.Random(rng_seed)
    by_number = {s.get("scene"): s for s in reply.get("scenes", []) if isinstance(s, dict)}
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
            said = _said_at(o.get("on"), dialogue[idx]["spoken"]) if dialogue and o.get("on") else None
            if said is not None:  # appears on its word
                base["delay"] = round(min(said, max(dialogue[idx]["length"] - 1, 0)), 3)
                if base["motion"] not in ("grow", "drop"):
                    base["motion"] = "grow"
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
        if dialogue:
            d = dialogue[idx]
            entry["objects"] = [_in_hologram(o) for o in objects]
            entry.update(speaker=d["speaker"], mood=design.get("mood") if design.get("mood") in MOODS else "warm",
                         beats=make_beats(design.get("beats"), d["speaker"], d["spoken"], d["length"]))
        out.append(entry)
    return out


def is_dialogue(plan):
    """The Host and Agy play only in the dialogue look and only when every scene has a known voice."""
    return plan.get("look") == "dialogue" and all(s.get("speaker") in ("A", "B") for s in plan["scenes"])


def build_brief(inputs):
    """Build the scene-by-scene user prompt for Claude/AGY, including palette, look rules, dialogue stage, and on-screen beats."""
    plan = inputs["motion_plan"]
    board = inputs["storyboard"]["scenes"]
    look = plan.get("look", "3d")
    partner = plan.get("partner_name") or "Partner"
    brief = [f"Video topic: {plan.get('topic', '')}",
             f"Background colour {plan['palette']['bg']}, accent {plan['palette']['accent']}, secondary {plan['palette']['secondary']}, "
             f"text {plan['palette']['text']}."]
    if is_dialogue(plan):
        brief.append(f"Style: the Host (speaker A) and {partner} (speaker B) in conversation. The speaker of each scene is fixed below.")
    elif look in ("3d", "dialogue"):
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
    dialogue = is_dialogue(plan)
    cameras = ("push-in", "orbit", "pan-right", "pull-out", "pan-left")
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

        if dialogue:  # seen as a hologram at under half size, so it has to fill its space
            edu[0].update(at=[0.0, 0.5, 2.6], scale=1.8)

        # Supporting pedestal + animated accent ring so every scene has clear depth and silhouette
        objs = [
            {"shape": "cylinder", "at": [0.0, 0.5, 1.65], "size": [1.8, 1.8, 0.16], "color": "secondary", "motion": "none"},
            {"shape": "ring", "at": [0.0, 0.5, 3.6], "size": [1.2, 1.2, 0.1], "turn": [90, 0, 0], "color": "accent", "glow": True, "motion": "spin", "speed": 0.8},
        ]
        entry = {
            "scene": b["scene"],
            "shows": f"Fallback 3D visual for scene {b['scene']}: {edu[0]['kind'].replace('_', ' ')}",
            "floor": True,
            "camera": cameras[idx % len(cameras)],
            "objects": objs,
            "edu_graphics": edu,
        }
        if dialogue:
            face, other = ("a", "b") if s["speaker"] == "A" else ("b", "a")
            entry["mood"] = MOODS[min(idx * 4 // max(len(board), 1), 2)] if idx < len(board) - 1 else "warm"  # darkens, then the lamp is back
            entry["beats"] = [
                {"shot": f"ots_{face}" if idx else "two_shot", "emotion": "curious", "gesture": "talk", "reaction": "nod"},
                {"shot": ("prop_focus", "insert")[idx % 2], "emotion": "surprised", "gesture": "point_prop", "reaction": "look_prop"},
                {"shot": f"closeup_{(face, other)[idx % 2]}", "emotion": ("thinking", "worried")[idx % 2], "gesture": "talk", "reaction": ("think", "recoil")[idx % 2]}]
        scenes_out.append(entry)
    return {"scenes": scenes_out}


def design(inputs):
    """Fills inputs["motion_plan"]["scenes"] with objects and dialogue direction drawn from the script.
    Falls back to deterministic 3D educational graphics if both Claude and AGY CLIs are exhausted."""
    plan = inputs["motion_plan"]
    board = inputs["storyboard"]["scenes"]
    dialogue = None
    if is_dialogue(plan):
        dialogue = [{"speaker": s["speaker"], "spoken": spoken, "length": s["end"] - s["start"]}
                    for s, spoken in zip(plan["scenes"], spoken_words(board, plan["scenes"], inputs.get("words") or []))]
    try:
        reply_text, usage = claude_cli.complete(None, "claude", [{"role": "system", "content": DIALOGUE_SYSTEM if dialogue else SYSTEM},
                                                                 {"role": "user", "content": build_brief(inputs)}],
                                                schema=DIALOGUE_SCHEMA if dialogue else SCHEMA)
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
    for scene, made in zip(plan["scenes"], sanitize(reply, [b["scene"] for b in board], inputs["production_id"], dialogue=dialogue)):
        scene.update(made)
    return usage
