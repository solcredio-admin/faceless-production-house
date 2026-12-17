"""Claude / AGY designs each scene's 3D picture and talking-head direction from the script (local CLI login, no API key).

The reply is data, never code: primitives with positions, sizes, colours and motions, plus dialogue shot/speaker
direction for 3D looks. Everything is clamped here, and blender_scenes.py only draws what is left."""
import json, math, re

import claude_cli

SHAPES = ("box", "sphere", "cylinder", "cone", "ring")
MOTIONS = ("none", "bob", "spin", "grow", "drop", "move", "pulse", "sway")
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
            "speaker": {"enum": list(SPEAKERS)}, "shot": {"enum": list(SHOTS)}, "emotion": {"enum": list(EMOTIONS)},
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
- For scale, money, or numbers: build rising comparison bars, stacked coins/blocks, or side-by-side size contrasts using "grow" with staggered "delay".
- For mechanisms or systems: show interlocking gears, orbits, flows, or cutaways using "spin", "move", and selective "glow": true on the active part.
- For history or progression: arrange landmarks left-to-right along x as a visual timeline or journey.
- Make Scene 1 an immediately arresting focal silhouette that pairs cleanly with the opening hook.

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
        if not objects:
            raise RuntimeError(f"the scene design has nothing to show for scene {number}")
        entry = {"floor": design.get("floor") is not False, "shows": str(design.get("shows", ""))[:200], "objects": objects}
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
        locked_setting = plan.get("setting")
        setting_note = f"The studio setting is LOCKED to '{locked_setting}'." if locked_setting else "Set video-level 'setting' ('cozy_room' or 'clean_studio')."
        brief.append(f"Style: 3D talking-head dialogue stage is ACTIVE (Speaker A = Host, Speaker B = {partner}). {setting_note} "
                     "For each scene pick 'shot' ('two_shot'/'ots_a'/'ots_b'/'closeup_a'/'closeup_b'/'prop_focus') and 'emotion', "
                     "respecting the listed Speaker when one is locked. "
                     "Build rich animated educational topic props (AI tools, UI cards, neural rings, comparison bars, psychological metaphors) "
                     "on the center desk inside x -1.5..1.5, y -0.2..1.3, z 1.5..4.6 so they frame cleanly between Host and " + partner + ".")
    elif look == "marker":
        brief.append("Style: black marker line drawing. Only outlines show, so use at most 20 large, separate objects per scene.")
    elif look in ("flat", "blocks"):
        brief.append("Style: flat colour seen straight on, no shading, so separate overlapping things with contrasting colours.")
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


def design(inputs):
    """Fills inputs["motion_plan"]["scenes"] with objects and dialogue direction drawn from the script."""
    plan = inputs["motion_plan"]
    board = inputs["storyboard"]["scenes"]
    dialogue = plan.get("look", "3d") in ("3d", "dialogue")
    locked = {s["scene"]: s["speaker"] for s in plan["scenes"] if s.get("speaker") in ("A", "B")}
    reply_text, usage = claude_cli.complete(None, "claude", [{"role": "system", "content": SYSTEM},
                                                             {"role": "user", "content": build_brief(inputs)}], schema=SCHEMA)
    reply = json.loads(reply_text)
    if dialogue and not plan.get("setting"):
        plan["setting"] = reply.get("setting") if reply.get("setting") in SETTINGS else "cozy_room"
    for scene, made in zip(plan["scenes"], sanitize(reply, [b["scene"] for b in board], inputs["production_id"], dialogue=dialogue, locked_speakers=locked)):
        scene.update(made)
    return usage
