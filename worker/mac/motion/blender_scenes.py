"""Runs inside Blender: the full-frame backdrop. Each channel look has its own presenter and world (casts.py; the Host and Agy are in
characters.py), and the objects designed from the script (worker/mac/scene_design.py) are the picture they show. Primitives only: no
downloaded models, textures or footage.

blender --background --factory-startup --python blender_scenes.py -- job.json
job.json: {"plan": {...}, "frames_dir": "...", "samples": n, "scale": percent, "frames": [frame numbers]}
"""
import json, math, os, sys
from pathlib import Path

import bpy
from mathutils import Euler, Matrix, Vector

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
import casts
import characters
import poses

job = json.loads(Path(sys.argv[sys.argv.index("--") + 1]).read_text())
plan = job["plan"]
FPS, PAL = plan["fps"], plan["palette"]
LOOK = plan.get("look", "3d")
SPEECH_SPANS = plan.get("speech_spans") or []
# the Host and Agy: two-voice scripts only. Every other video has the presenter of its look.
HAS_DIALOGUE = LOOK == "dialogue" and all(sc.get("beats") and sc.get("speaker") in ("A", "B") for sc in plan["scenes"])
if LOOK not in casts.CASTS:
    LOOK = "3d"
TAU = math.tau
WIDE = plan["width"] > plan["height"]

bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene


def linear(hex_color):
    c = [int(hex_color[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    return [x / 12.92 if x <= 0.04045 else ((x + 0.055) / 1.055) ** 2.4 for x in c] + [1.0]


MATS = {}


def material(color, glow=0.0, roughness=0.45):
    key = (color, glow, round(roughness, 2))
    if key not in MATS:
        m = bpy.data.materials.new("m")
        if not m.node_tree:
            m.use_nodes = True
        shader = m.node_tree.nodes["Principled BSDF"]
        shader.inputs["Base Color"].default_value = linear(color)
        shader.inputs["Roughness"].default_value = roughness
        if glow:
            shader.inputs["Emission Color"].default_value = linear(color)
            shader.inputs["Emission Strength"].default_value = glow
        m.diffuse_color = linear(color)  # what the flat looks draw
        MATS[key] = m
    return MATS[key]


ACCENT, SECOND, TEXT, BG = PAL["accent"], PAL["secondary"], PAL["text"], PAL["bg"]
MESHES = {}


def mesh_for(kind):
    """One shared mesh per primitive, so hundreds of objects stay cheap."""
    if kind not in MESHES:
        ops = {"cube": lambda: bpy.ops.mesh.primitive_cube_add(size=1),
               "ball": lambda: bpy.ops.mesh.primitive_uv_sphere_add(radius=0.5, segments=48, ring_count=24),
               "faceted": lambda: bpy.ops.mesh.primitive_ico_sphere_add(subdivisions=1, radius=0.5),
               "cylinder": lambda: bpy.ops.mesh.primitive_cylinder_add(radius=0.5, depth=1, vertices=48),
               "faceted2": lambda: bpy.ops.mesh.primitive_ico_sphere_add(subdivisions=2, radius=0.5),
               "taper": lambda: bpy.ops.mesh.primitive_cone_add(radius1=0.5, radius2=0.36, depth=1, vertices=8),
               "cone4": lambda: bpy.ops.mesh.primitive_cone_add(radius1=0.5, depth=1, vertices=5),
               "cyl12": lambda: bpy.ops.mesh.primitive_cylinder_add(radius=0.5, depth=1, vertices=12),
               "cone8": lambda: bpy.ops.mesh.primitive_cone_add(radius1=0.5, depth=1, vertices=8),
               "cone": lambda: bpy.ops.mesh.primitive_cone_add(radius1=0.5, depth=1, vertices=32),
               "hoop": lambda: bpy.ops.mesh.primitive_torus_add(major_radius=0.5, minor_radius=0.007, major_segments=72, minor_segments=6),
               "ring": lambda: bpy.ops.mesh.primitive_torus_add(major_radius=0.5, minor_radius=0.025, major_segments=72)}
        ops[kind]()
        obj = bpy.context.object
        mesh = obj.data
        if kind in ("ball", "ring", "hoop"):
            for p in mesh.polygons:
                p.use_smooth = True
        mesh.materials.append(None)
        bpy.data.objects.remove(obj)
        MESHES[kind] = mesh
    return MESHES[kind]


class Set:
    """The objects of one scene and how they move. u is 0..1 through the scene, t is seconds into it."""

    def __init__(self, name):
        self.group = bpy.data.collections.new(name)
        scene.collection.children.link(self.group)
        self.moves = []

    def add(self, kind, color, at=(0, 0, 0), size=(1, 1, 1), turn=(0, 0, 0), glow=0.0, rough=0.45, move=None):
        obj = bpy.data.objects.new(kind, casts.Kit.box(size, 0.22 if LOOK == "clay" else 0.07) if kind == "box" else mesh_for(kind))
        self.group.objects.link(obj)
        obj.material_slots[0].link = "OBJECT"
        obj.material_slots[0].material = material(color, glow, rough)
        obj.location, obj.scale, obj.rotation_euler = at, size, turn
        if move:
            self.moves.append((obj, move, Vector(at), Vector(size), Vector(turn)))
        return obj

    def pose(self, t, u):
        for obj, move, at, size, turn in self.moves:
            move(obj, t, u, at, size, turn)


MESH = {"box": "box", "sphere": "ball", "cylinder": "cylinder", "cone": "cone", "ring": "ring"}


def motion(o):
    """How one designed object moves. t is seconds into the scene, u is 0..1 through it; at/size/turn are its resting pose."""
    kind, speed, delay = o["motion"], o["speed"], o["delay"]
    pivot, shift, height = Vector(o["pivot"]), Vector(o["to"]) - Vector(o["at"]), o["size"][2]

    def move(obj, t, u, at, size, turn):
        if kind == "bob":
            obj.location = at + Vector((0, 0, 0.25 * math.sin(t * 2 * speed + at.x)))
        elif kind == "spin":
            r = Matrix.Rotation(t * speed, 3, o["axis"].upper())
            obj.location = pivot + r @ (at - pivot)
            obj.rotation_euler = (r @ Euler(turn).to_matrix()).to_euler()
        elif kind == "grow":
            p = min(max((t - delay) / 0.7, 0), 1)
            k = max(1 + 2.70158 * (p - 1) ** 3 + 1.70158 * (p - 1) ** 2, 0.001)
            obj.scale = (size.x * k, size.y * k, size.z * k)
            obj.location = (at.x, at.y, at.z - height * (1 - k) / 2)
        elif kind == "drop":
            p = min(max((t - delay) / 0.6, 0), 1)
            obj.location = at + Vector((0, 0, (1 - p * p) * 14))
        elif kind == "move":
            obj.location = at + shift * (u * u * (3 - 2 * u))
        elif kind == "pulse":
            obj.scale = size * (1 + 0.12 * math.sin(t * 3 * speed))
        elif kind == "sway":
            obj.rotation_euler = (turn.x, turn.y + 0.08 * math.sin(t * 1.8 * speed + at.x), turn.z)
    return None if kind == "none" else move


ROLES = {"text": TEXT, "accent": ACCENT, "secondary": SECOND}
CAST = casts.CASTS[LOOK]
stage_group = bpy.data.collections.new("stage")
scene.collection.children.link(stage_group)
if HAS_DIALOGUE:
    room = characters.build_stage(stage_group, mesh_for, material)
    act = characters.build_duo(stage_group, mesh_for, material)
else:
    cast = casts.Cast(LOOK, stage_group, mesh_for, material, WIDE)

sets = []
for i, sc in enumerate(plan["scenes"]):
    s = Set(f"s{i}")
    for o in sc["objects"]:
        color, glow, rough = ROLES.get(o["color"], o["color"]), 0.0, 0.45
        kind = MESH[o["shape"]]
        if not HAS_DIALOGUE:
            color, glow, rough = CAST["finish"](color)
            kind = CAST["meshes"].get(kind, kind)
        s.add(kind, color, o["at"], o["size"], [math.radians(a) for a in o["turn"]], glow=1.6 if o["glow"] else glow, rough=rough, move=motion(o))
    s.root = bpy.data.objects.new("picture", None)  # one handle on the whole picture
    s.group.objects.link(s.root)
    if HAS_DIALOGUE:
        s.root.scale = (characters.HOLO_SCALE,) * 3
    else:
        scale, s.root.location, *s.picture = cast.place(sc["objects"])
        s.root.scale = (scale,) * 3
        if not sc.get("beats"):  # a plan written by hand
            sc["beats"] = [{"t": 0.0, "shot": "wide", "emotion": "explaining", "gesture": "talk"}]
    for obj in list(s.group.objects):
        if obj is not s.root:
            obj.parent = s.root
    sets.append(s)

world = bpy.data.worlds.new("w")
scene.world = world
if not world.node_tree:
    world.use_nodes = True
world.node_tree.nodes["Background"].inputs["Color"].default_value = linear(BG if HAS_DIALOGUE else CAST["world_color"])
world.node_tree.nodes["Background"].inputs["Strength"].default_value = 1.0 if HAS_DIALOGUE else 0.6
sun_rig = (("key", 3.0, (0.75, 0.25, 0.5), "#fff4e6"), ("fill", 1.1, (1.2, -0.5, -0.9), "#cfe4ff"),
           ("rim", 0.85, (2.2, 0.1, 0.4), "#dbeafe"))
for name, energy, angle, color in sun_rig if HAS_DIALOGUE else ():  # faint: the lamp does the work
    sun = bpy.data.lights.new(name, "SUN")
    sun.energy, sun.color, sun.angle = energy * 0.16, linear(color)[:3], 0.28
    obj = bpy.data.objects.new(name, sun)
    obj.rotation_euler = angle
    scene.collection.objects.link(obj)

cam = bpy.data.objects.new("cam", bpy.data.cameras.new("cam"))
cam.data.lens, cam.data.sensor_fit, cam.data.sensor_height = 40, "VERTICAL", 36
scene.collection.objects.link(cam)
scene.camera = cam


r = scene.render
# Cycles, not Eevee: the server has no GPU, where Eevee needs 50 s a frame. Few samples, then the denoiser.
r.engine = "CYCLES"
c = scene.cycles
c.device, c.samples, c.use_adaptive_sampling, c.use_denoising, c.denoiser = "CPU", job["samples"], False, True, "OPENIMAGEDENOISE"
c.denoising_quality, c.denoising_prefilter = "FAST", "NONE"
c.max_bounces, c.diffuse_bounces, c.glossy_bounces, c.transmission_bounces, c.volume_bounces = 2, 2, 1, 0, 0
c.caustics_reflective = c.caustics_refractive = False
c.sample_clamp_indirect = 3.0
r.use_persistent_data = True
scene.view_settings.view_transform = "Standard"
r.resolution_x, r.resolution_y, r.resolution_percentage = plan["width"], plan["height"], job["scale"]
r.image_settings.file_format, r.image_settings.quality = "JPEG", 92

shown = None
for n in job["frames"]:
    time_s = (n - 1) / FPS
    i = next((k for k, sc in enumerate(plan["scenes"]) if sc["start"] <= time_s < sc["end"]), len(plan["scenes"]) - 1)
    if i != shown:
        for k, s in enumerate(sets):
            s.group.hide_render = k != i
        shown = i
    sc = plan["scenes"][i]
    t = time_s - sc["start"]
    u = min(max(t / max(sc["end"] - sc["start"], 0.1), 0), 1)
    sets[i].pose(t, u)
    if HAS_DIALOGUE:
        k, into = poses.beat_at(sc["beats"], t)
        beat = sc["beats"][k]
        until = sc["beats"][k + 1]["t"] if k + 1 < len(sc["beats"]) else sc["end"] - sc["start"]
        shot_u = min(into / max(until - beat["t"], 0.1), 1)
        sets[i].root.location = characters.HOLO_AT + Vector((0, 0, 0.05 * math.sin(time_s * 1.6)))
        before = plan["scenes"][i - 1] if i else sc
        p = poses.ease(t / 0.8)
        lamp, glow = (a + (b - a) * p for a, b in zip(characters.MOODS[before["mood"]], characters.MOODS[sc["mood"]]))
        room(time_s, lamp, glow)
        act(t, time_s, sc, glow, SPEECH_SPANS or sc.get("speech"))
        characters.aim_dialogue(cam, beat["shot"], shot_u, sc["camera"])
    else:
        cast.frame(cam, t, time_s, sc, plan["scenes"][i - 1] if i else sc, SPEECH_SPANS or sc.get("speech"), sets[i].picture)
    done, part = (Path(job["frames_dir"]) / f"{name}.jpg" for name in (f"{n:05d}", f"part-{n:05d}"))
    r.filepath = str(part)
    bpy.ops.render.render(write_still=True)
    os.replace(part, done)  # an interrupted render never leaves half a frame under its real name
