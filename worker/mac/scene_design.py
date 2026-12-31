"""Claude / AGY designs each scene's 3D picture from the script and directs who presents it: the one
presenter of the channel's look (motion/casts.py), or the Host and Agy for a two-voice script. Beats start on a spoken word, each with a
shot, an emotion and what the characters do.

The reply is data, never code: primitives with positions, sizes, colours and motions, plus names from fixed lists. Everything is clamped here, and blender_scenes.py only draws what is left."""
import copy, json, math, re

SHAPES = ("box", "sphere", "cylinder", "cone", "ring")
MOTIONS = ("none", "bob", "spin", "grow", "drop", "move", "pulse", "sway")
CAMERAS = ("push-in", "pull-out", "pan-left", "pan-right", "orbit")
EDU_GRAPHICS = ("comparison_bars", "scale_comparison", "timeline", "flow_steps", "route_map")
SHOTS = ("two_shot", "ots_a", "ots_b", "closeup_a", "closeup_b", "low_b", "prop_focus", "insert")
EMOTIONS = ("curious", "excited", "skeptical", "thinking", "explaining", "surprised", "worried", "ominous")
GESTURES = ("idle", "talk", "point_up", "point_prop", "look_prop", "shrug", "lean_in", "facepalm", "wave", "nod", "shake_head", "think",
            "throw_hands", "recoil", "loom", "spin")
MOODS = ("warm", "tense", "dread")
CAST_SHOTS = ("wide", "medium", "closeup", "low", "side", "prop_focus", "insert")  # one presenter: every look but the conversation
CAST_GESTURES = tuple(g for g in GESTURES if g not in ("loom", "spin")) + ("present",)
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

CAST_SCHEMA = copy.deepcopy(DIALOGUE_SCHEMA)
_beat = CAST_SCHEMA["properties"]["scenes"]["items"]["properties"]["beats"]["items"]
_beat["required"] = ["on", "shot", "emotion", "gesture"]
del _beat["properties"]["reaction"]
_beat["properties"].update(shot={"enum": list(CAST_SHOTS)}, gesture={"enum": list(CAST_GESTURES)})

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


# look -> the channel's world: who presents, how it stages, what the cameras do, what mood
WORLDS = {
    "3d": """A small white and orange workshop robot in a neon-blue maker lab, left. The picture stands on a round projector pad, right, lit by scan
rings. Stage it as a demo: machines, devices, chips, networks and app ideas as solid working models that switch on, spin and assemble part by
part. Cameras arc smoothly like a robot arm. Mood: bright, clever, playful; the robot is thrilled by what works and honest about what fails.
Avoid dark navy parts, they vanish in the lab: use white, orange, pink, cyan and yellow.""",
    "flat": """A papercraft analyst with round gold glasses and a navy suit in a city cut from green and gold card, right. The picture stands on two giant
paper coins, left. Stage it as a pop-up book: shops, products, factories, piles of money and charts as chunky folded paper models that pop up one
after the other. The camera only slides sideways past the layers. Mood: sunny, shrewd, a little cheeky; gains rise, losses drop and tumble.
Avoid mid green parts, they vanish in the city: use cream, gold, red, orange, sky blue and white.""",
    "marker": """A glowing white stick-figure astronaut with a pink helmet ring on a dark violet observatory deck, left. The picture floats inside two slow
gyroscope rings, right, in front of the stars. Stage it as a discovery: planets, probes, atoms, engines and cutaways that hang in space, orbit and
come apart. Use "floor": false. Cameras drift weightlessly. Mood: wonder first, then the exact mechanism. Avoid black and dark purple parts: use
white, pink, cyan, amber and light grey, and make the one part that matters glow.""",
    "blocks": """An old archivist with a wide felt hat, white moustache and red scarf behind the table of a candlelit map room, left. The picture stands on a
chart on the table, right, like a museum model. Stage it as evidence: ships, forts, crowns, wagons, ruins and tools of the period, with the
materials of the period. Cameras push in slowly like a documentary. Mood: hushed, a mystery that is solved piece by piece; use "tense" and "dread"
for the danger. Avoid dark brown parts: use brass, ivory, red, sea blue, stone grey and copper, and nothing modern.""",
    "clay": """A round coral clay character whose pink brain shows on top of the head, on a soft pastel blue stage, low left. The picture appears in the white
thought cloud above, so it is always what somebody thinks, feels or remembers. Stage inner life as things: a phone that pulls, a scale of two
choices, a door, a maze, a mask, a battery that runs empty. Soft round shapes. Cameras land with a soft bounce. Mood: warm, gently funny, on the
viewer's side. Avoid white and pale blue parts, they vanish in the cloud: use yellow, coral, deep blue, purple and green.""",
}

CAST_SYSTEM = SYSTEM + """

THIS VIDEO HAS ONE PRESENTER, and you direct it as an animated short film. The presenter and the world are already built and animated:
never build people, robots, furniture, walls or a background. Your objects are the TOPIC'S picture, the star of the scene. It is scaled to fill
its place beside the presenter, so design it as one clear, bold, centred model with nothing behind it: every object inside x -3.2..3.2, y -1..3,
z 0.3..6.5, about as wide as it is high. 6 to 30 entries, big parts, strong colours. No background layers, no scattered specks far from the model: they
would only make the model smaller. Ignore the "camera" field, beats carry the cameras.

The world and how it directs:
{world}

First read the whole script and plan the arc: hook, build-up, turn, payoff. Then give every scene:
- "mood": the light. "warm" (full light), "tense" (dimmed), "dread" (nearly dark). Mostly warm; save the others for the turn.
- "beats": 2 to 4 per scene (1 if it is under 2 s). A beat starts when its "on" word is spoken: copy one word exactly from that scene's
  narration, in spoken order; the first beat starts with the scene. Each beat is a camera cut plus acting, at least 1 second long:
  - "shot": wide (presenter, picture and world), medium (presenter from the waist with the edge of the picture), closeup (the face), low (looking up at the
    presenter), side (past the picture's side), prop_focus (the picture alone, straight on), insert (the picture alone, closer and from an angle).
  - "gesture": talk, present (open arm toward the picture), point_prop (points at it), look_prop, point_up (one finger: a key fact), shrug, lean_in,
    facepalm, wave, nod, shake_head, think, throw_hands (joy or outrage), recoil (a shock), idle.
  - "emotion": the presenter's face.
- Objects may carry "on" too: a spoken word at which that part appears, so the picture builds up as it is explained.

Directing rules: open the video on wide or medium with an instant gesture, never on idle. Show the picture (wide, prop_focus or insert) in every scene,
at the word that names it. Use closeup for a reaction, a question or the payoff. Do not repeat a shot in two beats running, and vary
the gestures: talk at most once per scene. The acting must be readable with the sound off."""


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
    """speaker: "A" or "B" in a conversation, None for the one presenter. The scene's beats with times in seconds: known names only, in order, at least MIN_BEAT_S long, never twice the same shot running."""
    face, other = ("a", "b") if speaker == "A" else ("b", "a")
    if speaker:
        shots, gestures, usual = SHOTS, GESTURES, f"ots_{face}"
        spare = ("two_shot", f"ots_{face}", f"closeup_{face}", f"closeup_{other}")
    else:
        shots, gestures, usual, spare = CAST_SHOTS, CAST_GESTURES, "medium", ("prop_focus", "medium", "wide")
    raw = [b for b in raw if isinstance(b, dict)][:MAX_BEATS] if isinstance(raw, list) else []
    raw = raw or [{"shot": usual}, {"shot": f"closeup_{face}" if speaker else "prop_focus", "gesture": "talk" if speaker else "present"}]  # a scene never plays as one still shot
    beats = []
    for i, b in enumerate(raw):
        last = beats[-1]["t"] if beats else 0.0
        t = 0.0 if not beats else _said_at(b.get("on"), spoken, last)
        if t is None:  # not a word of this scene: spread the beats out
            t = length * i / len(raw)
        if beats and (t < last + MIN_BEAT_S or t > length - MIN_BEAT_S):
            continue
        shot = b.get("shot") if b.get("shot") in shots else usual
        if beats and shot == beats[-1]["shot"]:
            shot = next(x for x in spare if x != shot)
        beats.append({"t": round(t, 3), "shot": shot, "emotion": b.get("emotion") if b.get("emotion") in EMOTIONS else "explaining",
                      "gesture": b.get("gesture") if b.get("gesture") in gestures else "talk",
                      **({"reaction": b.get("reaction") if b.get("reaction") in GESTURES else "idle"} if speaker else {})})
    return beats


def _in_hologram(o, wide=False):
    """Keeps one object inside the picture's own space, so nothing grows through the characters or the walls."""
    box = ((-7.0, 7.0) if wide else (-3.6, 3.6), (-1.5, 5.5), (0.1, 7.4))
    for key in ("at", "to", "pivot"):
        o[key] = [min(max(v, lo), hi) for v, (lo, hi) in zip(o[key], box)]
    o["size"] = [min(v, 7.0) for v in o["size"]]
    return o


def sanitize(reply, scenes, rng_seed=0, dialogue=None):
    """The reply as one flat, bounded object list per scene. Raises when a scene came back empty.
    dialogue: what direct() returns, one {"speaker": "A"|"B"|None, "spoken": [(word, s)], "length": s} per scene. With "spare" (a scene of
    fallback_design) a scene that came back empty or without beats gets that instead of an error."""
    import random
    rng = random.Random(rng_seed)
    by_number = {s.get("scene"): s for s in reply.get("scenes", []) if isinstance(s, dict)}
    out = []
    for idx, number in enumerate(scenes):
        design, objects = by_number.get(number) or {}, []
        spare = (dialogue[idx].get("spare") if dialogue else None) or {}
        if spare and not any(isinstance(o, dict) and o.get("shape") in SHAPES for o in design.get("objects") or []) and not any(
                expand_edu_graphic(g) for g in design.get("edu_graphics") or []):
            design = {**spare, "beats": design.get("beats") or spare["beats"]}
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
            if dialogue and not idx and said is None:
                base["delay"] -= 1.5  # the very first frame already shows the picture, not an empty stage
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
            entry["objects"] = [_in_hologram(o, d.get("wide")) for o in objects]
            if d["speaker"]:
                entry["speaker"] = d["speaker"]
            if d.get("speech"):
                entry["speech"] = d["speech"]
            entry.update(mood=design.get("mood") if design.get("mood") in MOODS else "warm",
                         beats=make_beats(design.get("beats") or spare.get("beats"), d["speaker"], d["spoken"], d["length"]))
        out.append(entry)
    return out


def is_dialogue(plan):
    """The Host and Agy play only in the dialogue look and only when every scene has a known voice."""
    return plan.get("look") == "dialogue" and all(s.get("speaker") in ("A", "B") for s in plan["scenes"])


def direct(inputs):
    """How this video is directed: (system prompt, reply schema, one entry per scene for sanitize)."""
    plan, board, words = inputs["motion_plan"], inputs["storyboard"]["scenes"], inputs.get("words") or []
    talk = is_dialogue(plan)
    stage = [{"speaker": s["speaker"] if talk else None, "spoken": spoken, "length": s["end"] - s["start"], "spare": spare,
              "wide": bool(inputs["storyboard"].get("chapter")),
              # a chapter's plan has no speech_spans, and the mouth needs them
              "speech": [] if plan.get("speech_spans") else [[w["s"], w["e"]] for w in words if s["start"] <= w["s"] < s["end"]]}
             for s, spoken, spare in zip(plan["scenes"], spoken_words(board, plan["scenes"], words), fallback_design(inputs)["scenes"])]
    if talk:
        return DIALOGUE_SYSTEM, DIALOGUE_SCHEMA, stage
    return CAST_SYSTEM.replace("{world}", WORLDS.get(plan.get("look"), WORLDS["3d"])), CAST_SCHEMA, stage


def build_brief(inputs):
    """Build the scene-by-scene user prompt for Claude/AGY, including palette, look rules, dialogue stage, and on-screen beats."""
    plan = inputs["motion_plan"]
    board = inputs["storyboard"]["scenes"]
    partner = plan.get("partner_name") or "Partner"
    brief = [f"Video topic: {plan.get('topic', '')}",
             f"Background colour {plan['palette']['bg']}, accent {plan['palette']['accent']}, secondary {plan['palette']['secondary']}, "
             f"text {plan['palette']['text']}."]
    if is_dialogue(plan):
        brief.append(f"Style: the Host (speaker A) and {partner} (speaker B) in conversation. The speaker of each scene is fixed below.")
    else:
        brief.append("Style: one presenter shows the topic's picture in the channel's own world, both already built. Every object belongs to the picture.")
    chapter = inputs["storyboard"].get("chapter")
    if chapter:
        brief.append("This is one chapter of a 16:9 episode, so ignore the 9:16 limits: make the picture about twice as wide as high, "
                     "inside x -6.5..6.5, z 0.3..6.5. Titles and numbers appear above it, captions below.")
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


def _part(shape, at, size, color, turn=(0, 0, 0), motion="none", glow=False, **more):
    return {"shape": shape, "at": list(at), "size": list(size), "color": color, "turn": list(turn), "motion": motion, "glow": glow, **more}


# Ready-made models for the fallback: what the narration mentions, as (words, parts).
STOCK_MODELS = (
    (("ai", "chip", "chips", "computer", "software", "app", "model", "data", "algorithm", "code", "agent", "agents"), [
        _part("box", (0, 0, 3), (3.4, 0.5, 3.4), "#1f2937"), _part("box", (0, -0.35, 3), (2.0, 0.4, 2.0), "accent", motion="pulse", glow=True),
        *(_part("box", (x, 0, 1.75 + 0.85 * k), (0.7, 0.2, 0.3), "#fbbf24", motion="grow", delay=0.1 * k) for x in (-2.0, 2.0) for k in range(4)),
        *(_part("box", (-1.25 + 0.85 * k, 0, z), (0.3, 0.2, 0.7), "#fbbf24", motion="grow", delay=0.1 * k) for z in (1.0, 5.0) for k in range(4))]),
    (("money", "dollar", "dollars", "price", "profit", "bank", "cash", "cost", "sales", "revenue", "sold", "company", "business"), [
        *(_part("cylinder", (x, 0, 0.7 + 0.42 * k), (1.6, 1.6, 0.36), "#facc15" if k % 2 else "#d99a08", motion="drop", delay=0.12 * k + 0.1 * n)
          for n, (x, h) in enumerate(((-1.9, 4), (0, 7), (1.9, 11))) for k in range(h))]),
    (("brain", "mind", "memory", "think", "thinking", "thought", "habit", "feel", "feeling", "emotion", "fear", "psychology"), [
        _part("sphere", (0, 0, 3.5), (4.6, 3.0, 3.4), "#d9488b"), _part("sphere", (1.45, 0.1, 2.0), (1.7, 1.6, 1.1), "#c03a78"),
        _part("cylinder", (0.55, 0.1, 1.35), (0.6, 0.6, 1.5), "#c03a78", (0, 12, 0)),
        *(_part("sphere", (x, -1.5 * math.sqrt(max(1 - (x / 2.3) ** 2 - ((z - 3.5) / 1.7) ** 2, 0.02)), z), (1.15, 0.62, 0.52), "#ff8fb8" if k % 2 else "#f77fae",
                (0, (35, -30, 12)[(k + r) % 3], 0), "pulse", speed=0.5)  # folds over the front
          for r, (z, xs) in enumerate(((4.75, (-0.7, 0.35, 1.2)), (4.2, (-1.55, -0.6, 0.45, 1.5)), (3.6, (-1.85, -0.9, 0.1, 1.05, 1.9)), (3.0, (-1.6, -0.6, 0.4, 1.4)), (2.45, (-1.0, 0.0))))
          for k, x in enumerate(xs))]),
    (("rocket", "launch", "launched", "nasa", "spacecraft", "mission", "voyager", "moon", "mars", "orbit"), [
        _part("cylinder", (0, 0, 3.2), (1.5, 1.5, 3.2), "#f1f5f9", motion="bob"), _part("cone", (0, 0, 5.6), (1.5, 1.5, 1.6), "#ef4444", motion="bob"),
        _part("sphere", (0, -0.72, 3.9), (0.75, 0.3, 0.75), "#38bdf8", motion="bob", glow=True),
        *(_part("box", (0.95 * s, 0, 1.9), (0.7, 0.2, 1.3), "#ef4444", (0, 22 * s, 0), "bob") for s in (-1, 1)),
        _part("cone", (0, 0, 0.9), (1.0, 1.0, 1.5), "#fb923c", (180, 0, 0), "pulse", True, speed=3)]),
    (("earth", "planet", "world", "global", "ocean", "climate", "sun", "star", "space"), [
        _part("sphere", (0, 0, 3.2), (3.8, 3.8, 3.8), "#2f80c9"),
        *(_part("sphere", at, size, "#4caf6a", motion="spin", pivot=[0, 0, 3.2], speed=0.4) for at, size in (
            ((-0.8, -1.2, 3.9), (1.5, 1.1, 1.3)), ((0.9, -1.2, 2.7), (1.3, 1.1, 1.5)), ((0.4, 1.3, 3.9), (1.7, 1.0, 1.2)), ((-1.1, 1.0, 2.5), (1.2, 1.1, 1.2)))),
        _part("ring", (0, 0, 3.2), (5.2, 5.2, 2.5), "accent", (15, 10, 0), "spin", True, speed=0.5)]),
    (("ship", "ships", "sail", "sailed", "sea", "navy", "crew", "voyage", "harbor"), [
        _part("box", (0, 0, 1.6), (4.2, 1.5, 0.9), "#8a4b22", motion="sway"), _part("cone", (2.5, 0, 1.75), (0.9, 1.3, 1.3), "#8a4b22", (0, 90, 0), "sway"),
        *(_part("cylinder", (x, 0, 3.7), (0.18, 0.18, 3.6), "#5b3417", motion="sway") for x in (-1.0, 0.9)),
        *(_part("box", (x, -0.15, z), (w, 0.12, 1.15), "#f4ead2", motion="sway") for x in (-1.0, 0.9) for z, w in ((3.2, 1.75), (4.6, 1.35))),
        _part("box", (1.25, 0, 5.7), (0.8, 0.06, 0.45), "#dc2626", motion="sway"), _part("box", (0, 0, 0.9), (6.0, 2.4, 0.5), "#2f7fb5")]),
    (("king", "queen", "empire", "emperor", "rome", "roman", "castle", "fort", "city", "ruler", "ancient", "temple"), [
        _part("box", (0, 0, 0.8), (5.2, 2.2, 0.4), "#b8ab93"), _part("box", (0, 0, 1.15), (4.6, 1.9, 0.35), "#cabda4"),
        *(_part("cylinder", (-1.8 + 1.2 * k, -0.3, 2.8), (0.55, 0.55, 3.0), "#efe6d2", motion="grow", delay=0.15 * k) for k in range(4)),
        _part("box", (0, 0, 4.5), (4.8, 1.9, 0.45), "#cabda4", motion="drop", delay=0.7), _part("box", (0, 0, 4.95), (3.4, 1.6, 0.5), "#efe6d2", motion="drop", delay=0.85),
        _part("box", (0, 0, 5.4), (1.8, 1.4, 0.45), "accent", motion="drop", delay=1.0)]),
    (("engine", "machine", "mechanism", "factory", "gear", "works", "built", "build", "invented", "bridge", "power"), [
        *(_part("cylinder", (x, 0, z), (d, d, 0.5), c, (90, 0, 0)) for x, z, d, c in ((-1.0, 3.5, 2.9, "#94a3b8"), (1.35, 2.2, 1.8, "accent"))),
        *(_part("box", (x + r * math.cos(a), 0, z + r * math.sin(a)), (0.55, 0.45, 0.45), c, (0, -math.degrees(a), 0), "spin", axis="y", pivot=[x, 0, z], speed=v)
          for x, z, r, n, c, v in ((-1.0, 3.5, 1.55, 10, "#94a3b8", 0.6), (1.35, 2.2, 1.0, 6, "accent", -1.0)) for a in (math.tau * k / n for k in range(n))),
        _part("cylinder", (-1.0, -0.35, 3.5), (1.0, 1.0, 0.3), "#f97316", (90, 0, 0), "pulse"), _part("cylinder", (1.35, -0.35, 2.2), (0.6, 0.6, 0.3), "#f1f5f9", (90, 0, 0))]),
    (("phone", "scroll", "scrolling", "social", "video", "notification", "attention", "message"), [
        _part("box", (0, 0, 3.2), (2.7, 0.35, 4.8), "#1f2937"), _part("box", (0, -0.2, 3.25), (2.4, 0.1, 4.2), "#3b82f6", glow=True),
        *(_part("box", (0, -0.35, 1.9 + 1.15 * k), (1.9, 0.15, 0.85), c, motion="grow", delay=0.25 * k) for k, c in enumerate(("#ffd23f", "#ffffff", "#ff8a7a"))),
        _part("sphere", (1.4, -0.4, 5.5), (1.0, 0.8, 1.0), "#ef4444", motion="pulse", speed=2, glow=True)]),
    (("time", "hour", "hours", "minute", "minutes", "clock", "late", "wait", "years"), [
        _part("cylinder", (0, 0, 3.2), (4.4, 4.4, 0.5), "#f8fafc", (90, 0, 0)), _part("ring", (0, -0.25, 3.2), (4.5, 4.5, 6), "accent", (90, 0, 0)),
        *(_part("box", (1.75 * math.sin(a), -0.32, 3.2 + 1.75 * math.cos(a)), (0.16, 0.1, 0.42), "#334155", (0, math.degrees(a), 0)) for a in (math.tau * k / 12 for k in range(12))),
        _part("box", (0, -0.4, 3.95), (0.18, 0.1, 1.5), "#0f172a", motion="spin", axis="y", pivot=[0, -0.4, 3.2], speed=1.2),
        _part("box", (0.5, -0.45, 3.2), (1.0, 0.1, 0.22), "#ef4444", motion="spin", axis="y", pivot=[0, -0.45, 3.2], speed=0.15)]),
)

# The fallback's direction: three beats a scene, never the same two scenes running.
STOCK_BEATS = tuple([{"shot": shot, "emotion": emotion, "gesture": gesture} for shot, emotion, gesture in beats] for beats in (
    (("wide", "excited", "present"), ("closeup", "curious", "talk"), ("prop_focus", "surprised", "point_prop")),
    (("medium", "explaining", "point_up"), ("insert", "explaining", "talk"), ("low", "thinking", "think")),
    (("side", "curious", "look_prop"), ("medium", "skeptical", "shrug"), ("wide", "excited", "throw_hands")),
    (("prop_focus", "surprised", "point_prop"), ("closeup", "worried", "shake_head"), ("wide", "explaining", "present")),
    (("low", "surprised", "recoil"), ("prop_focus", "explaining", "present"), ("closeup", "excited", "nod"))))


def fallback_design(inputs):
    """Deterministic scene design: used when both CLIs are exhausted or unreachable, and for a scene the reply left empty.
    Topic models and diagrams picked by the words of the narration, with varied shots and gestures."""
    plan = inputs["motion_plan"]
    board = inputs["storyboard"]["scenes"]
    dialogue = is_dialogue(plan)
    cameras = ("push-in", "orbit", "pan-right", "pull-out", "pan-left")
    scenes_out, last = [], None
    for idx, (b, s) in enumerate(zip(board, plan["scenes"])):
        said = [_plain(w) for w in (b.get("narration") or "").split()]
        has = lambda *keys: any(k in said for k in keys)
        diagram = {"at": [0.0, 0.5, 2.6 if dialogue else 2.3], "scale": 1.8 if dialogue else 0.9}  # a hologram is seen at under half size
        # the model with the most words in this scene, but not the one just shown
        hits, k = max(((sum(w in keys for w in said), -k) for k, (keys, _) in enumerate(STOCK_MODELS) if k != last), default=(0, 0))
        objs, edu, last = [], [], None
        if has("percent", "times", "more", "less", "compared", "faster", "billion", "million") and idx % 2:
            edu = [{"kind": "comparison_bars", "values": [0.28, 0.62, 1.0], "active": 2, **diagram}]
        elif hits:
            last, objs = -k, copy.deepcopy(STOCK_MODELS[-k][1])
        elif has("year", "century", "history", "ago", "first", "then") or any(re.fullmatch(r"1\d{3}|20\d\d", w) for w in said):
            edu = [{"kind": "timeline", "nodes": 4, "active": min(3, idx % 4), **diagram}]
        elif has("step", "steps", "how", "process", "because", "causes", "leads"):
            edu = [{"kind": "flow_steps", "nodes": 3, "active": idx % 3, **diagram}]
        elif has("distance", "route", "journey", "travel", "map"):
            edu = [{"kind": "route_map", **diagram}]
        else:
            edu = [{"kind": "scale_comparison", "values": [0.35, 1.0], **diagram}]
        entry = {
            "scene": b["scene"],
            "shows": f"Fallback 3D visual for scene {b['scene']}: {edu[0]['kind'].replace('_', ' ') if edu else STOCK_MODELS[last][0][0]}",
            "floor": True,
            "camera": cameras[idx % len(cameras)],
            "objects": objs,
            "edu_graphics": edu,
            "mood": MOODS[min(idx * 4 // max(len(board), 1), 2)] if dialogue and idx < len(board) - 1 else "warm",  # darkens, then the lamp is back
        }
        if dialogue:
            face, other = ("a", "b") if s["speaker"] == "A" else ("b", "a")
            entry["beats"] = [
                {"shot": f"ots_{face}" if idx else "two_shot", "emotion": "curious", "gesture": "talk", "reaction": "nod"},
                {"shot": ("prop_focus", "insert")[idx % 2], "emotion": "surprised", "gesture": "point_prop", "reaction": "look_prop"},
                {"shot": f"closeup_{(face, other)[idx % 2]}", "emotion": ("thinking", "worried")[idx % 2], "gesture": "talk", "reaction": ("think", "recoil")[idx % 2]}]
        else:
            entry["beats"] = copy.deepcopy(STOCK_BEATS[idx % len(STOCK_BEATS)])
            if 0 < idx < len(board) - 1 and idx == len(board) * 2 // 3:
                entry["mood"] = "tense"  # the turn
        scenes_out.append(entry)
    return {"scenes": scenes_out}


def design(inputs, call):
    """Fills inputs["motion_plan"]["scenes"] with objects and direction drawn from the script. call(messages, schema) -> reply text:
    Agy or Claude. There is no stand-in for a missing answer: the video waits rather than being drawn from a template."""
    plan = inputs["motion_plan"]
    board = inputs["storyboard"]["scenes"]
    system, schema, stage = direct(inputs)
    reply = json.loads(call([{"role": "system", "content": system}, {"role": "user", "content": build_brief(inputs)}], schema))
    for scene, made in zip(plan["scenes"], sanitize(reply, [b["scene"] for b in board], inputs["production_id"], dialogue=stage)):
        scene.update(made)
