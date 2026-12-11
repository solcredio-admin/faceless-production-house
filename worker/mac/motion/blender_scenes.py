"""Runs inside Blender: the full-frame 3D backdrop, one small animated set per scene, built from primitives.
No downloaded models, textures or footage.

blender --background --factory-startup --python blender_scenes.py -- job.json
job.json: {"plan": {...}, "frames_dir": "...", "samples": n, "scale": percent, "only": [frame numbers] or null}
"""
import json, math, random, sys
from pathlib import Path

import bpy
from mathutils import Vector

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
import looks

job = json.loads(Path(sys.argv[sys.argv.index("--") + 1]).read_text())
plan = job["plan"]
FPS, PAL = plan["fps"], plan["palette"]
LOOK = plan.get("look", "3d")  # 3d: lit sets; flat: cut-outs; blocks: bold vox graphics; marker: stick figure
TAU = math.tau

bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene


def linear(hex_color):
    c = [int(hex_color[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    return [x / 12.92 if x <= 0.04045 else ((x + 0.055) / 1.055) ** 2.4 for x in c] + [1.0]


def mix(a, b, f):
    x, y = (int(a[i:i + 2], 16) for i in (1, 3, 5)), (int(b[i:i + 2], 16) for i in (1, 3, 5))
    return "#" + "".join(f"{round(p + (q - p) * f):02x}" for p, q in zip(x, y))


MATS = {}


def material(color, glow=0.0):
    key = (color, glow)
    if key not in MATS:
        m = bpy.data.materials.new("m")
        if not m.node_tree:
            m.use_nodes = True
        shader = m.node_tree.nodes["Principled BSDF"]
        shader.inputs["Base Color"].default_value = linear(color)
        shader.inputs["Roughness"].default_value = 0.45
        if glow:
            shader.inputs["Emission Color"].default_value = linear(color)
            shader.inputs["Emission Strength"].default_value = glow
        m.diffuse_color = linear(color)  # what the flat looks draw
        MATS[key] = m
    return MATS[key]


ACCENT, SECOND, TEXT, BG = PAL["accent"], PAL["secondary"], PAL["text"], PAL["bg"]
GROUND = mix(BG, SECOND, 0.25)
MESHES = {}


def mesh_for(kind):
    """One shared mesh per primitive, so hundreds of objects stay cheap."""
    if kind not in MESHES:
        ops = {"cube": lambda: bpy.ops.mesh.primitive_cube_add(size=1),
               "ball": lambda: bpy.ops.mesh.primitive_uv_sphere_add(radius=0.5, segments=48, ring_count=24),
               "cylinder": lambda: bpy.ops.mesh.primitive_cylinder_add(radius=0.5, depth=1, vertices=48),
               "cone": lambda: bpy.ops.mesh.primitive_cone_add(radius1=0.5, depth=1, vertices=32),
               "ring": lambda: bpy.ops.mesh.primitive_torus_add(major_radius=0.5, minor_radius=0.025, major_segments=72)}
        ops[kind]()
        obj = bpy.context.object
        mesh = obj.data
        if kind in ("ball", "ring"):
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

    def add(self, kind, color, at=(0, 0, 0), size=(1, 1, 1), turn=(0, 0, 0), glow=0.0, move=None):
        obj = bpy.data.objects.new(kind, mesh_for(kind))
        self.group.objects.link(obj)
        obj.material_slots[0].link = "OBJECT"
        obj.material_slots[0].material = material(color, glow)
        obj.location, obj.scale, obj.rotation_euler = at, size, turn
        if move:
            self.moves.append((obj, move, Vector(at), Vector(size), Vector(turn)))
        return obj

    def pose(self, t, u):
        for obj, move, at, size, turn in self.moves:
            move(obj, t, u, at, size, turn)


def bob(amount, speed, phase=0.0):
    def move(obj, t, u, at, size, turn):
        obj.location = at + Vector((0, 0, amount * math.sin(t * speed + phase)))
    return move


def spin(speed, axis=2):
    def move(obj, t, u, at, size, turn):
        rot = list(turn)
        rot[axis] += t * speed
        obj.rotation_euler = rot
    return move


def orbit(radius, speed, phase, height, tilt=0.0):
    def move(obj, t, u, at, size, turn):
        a = phase + t * speed
        obj.location = (radius * math.cos(a), radius * math.sin(a), height + radius * math.sin(a) * tilt)
    return move


def grow(delay, height):
    """Rise from the ground, with a small overshoot."""
    def move(obj, t, u, at, size, turn):
        p = min(max((t - delay) / 0.7, 0), 1)
        k = 1 + 2.70158 * (p - 1) ** 3 + 1.70158 * (p - 1) ** 2
        obj.scale = (size.x, size.y, max(height * k, 0.01))
        obj.location = (at.x, at.y, height * k / 2)
    return move


def floor(s, color=GROUND):
    s.add("cylinder", color, (0, 0, -0.2), (60, 60, 0.4))


def globe(s, rng):
    floor(s)
    s.add("ball", SECOND, (0, 0, 3.4), (5, 5, 5), move=bob(0.15, 1.2))
    for _ in range(170):  # land: clustered studs on the sphere
        lon, lat = rng.gauss(rng.choice((0, 2.1, 4.2)), 0.45), rng.gauss(rng.choice((0.5, -0.3)), 0.3)
        d = Vector((math.cos(lat) * math.cos(lon), math.cos(lat) * math.sin(lon), math.sin(lat)))
        def ride(obj, t, u, at, size, turn, d=d):
            a = t * 0.45
            v = Vector((d.x * math.cos(a) - d.y * math.sin(a), d.x * math.sin(a) + d.y * math.cos(a), d.z))
            obj.location = v * 2.5 + Vector((0, 0, 3.4 + 0.15 * math.sin(t * 1.2)))
        s.add("ball", mix(ACCENT, SECOND, rng.random() * 0.3), size=(0.34, 0.34, 0.34), move=ride)
    for i in range(3):
        s.add("ring", TEXT, (0, 0, 3.4), (7 + i, 7 + i, 7 + i), (0.35 + i * 0.3, 0.2 * i, 0), glow=0.6, move=spin(0.2 + 0.1 * i))
        s.add("ball", ACCENT, size=(0.4, 0.4, 0.4), glow=2.0, move=orbit(3.5 + i * 0.5, 0.9 - 0.2 * i, i * 2, 3.4, 0.3))


def city(s, rng):
    floor(s)
    for x in range(-4, 5):
        for y in range(-3, 7):
            if (abs(x) < 1 and y < 1) or rng.random() > D:
                continue
            h = rng.uniform(1.0, 4.5) + max(y, 0) * 0.4
            at = (x * 1.5, y * 1.5, 0)
            color = rng.choice((SECOND, mix(SECOND, BG, 0.35), mix(SECOND, TEXT, 0.25), ACCENT))
            s.add("cube", color, at, (1.1, 1.1, h), move=grow(0.04 * (abs(x) + y + 3), h))
    for i in range(10):
        lane = rng.choice((-0.75, 0.75))
        def drive(obj, t, u, at, size, turn, lane=lane, off=i * 1.7, speed=rng.uniform(2, 4)):
            obj.location = (lane, (off + t * speed) % 16 - 6, 0.2)
        s.add("cube", ACCENT, size=(0.3, 0.55, 0.25), glow=1.5, move=drive)


def coins(s, rng):
    floor(s)
    gold = ("#f2c14e", "#e0a526", "#ffd97a")
    for i, (x, y, n) in enumerate(((-2.6, 0.5, 9), (0, 1.5, 15), (2.6, 0, 6), (-1.2, -2, 3), (1.8, 3.5, 11))):
        for k in range(max(2, round(n * rng.uniform(0.5, 1.2) * (0.6 + D * 0.5)))):
            def drop(obj, t, u, at, size, turn, start=0.08 * k + 0.1 * i):
                p = min(max((t - start) / 0.45, 0), 1)
                obj.location = (at.x, at.y, at.z + (1 - p * p) * 9)
            s.add("cylinder", gold[k % 3], (x + rng.uniform(-0.07, 0.07), y, 0.15 + k * 0.3), (1.8, 1.8, 0.24), move=drop)
    for i in range(14):
        s.add("cylinder", gold[i % 3], (rng.uniform(-4, 4), rng.uniform(-1, 4), rng.uniform(4, 8)), (0.8, 0.8, 0.1),
              (1.4, 0, rng.random()), move=spin(rng.uniform(1, 3), 2))


def rocket(s, rng):
    def fly(dz, lean=0.0):
        def move(obj, t, u, at, size, turn):
            obj.location = at + Vector((0.12 * math.sin(t * 9), 0, dz + u * 4))
        return move
    s.add("ball", SECOND, (-3, 8, -4), (11, 11, 11), move=spin(0.1))
    s.add("cylinder", TEXT, (0, 0, 3), (1.6, 1.6, 3.4), move=fly(0))
    s.add("cone", ACCENT, (0, 0, 5.5), (1.6, 1.6, 1.6), move=fly(0))
    s.add("ball", SECOND, (0, -0.75, 3.6), (0.7, 0.4, 0.7), glow=0.5, move=fly(0))
    for a in range(3):
        angle = a * TAU / 3
        s.add("cone", ACCENT, (0.9 * math.cos(angle), 0.9 * math.sin(angle), 1.7), (0.8, 0.25, 1.4), (0, 0, angle), move=fly(0))
    for i in range(30):
        def trail(obj, t, u, at, size, turn, off=i / 30, jitter=(rng.uniform(-1, 1), rng.uniform(-1, 1))):
            p = (off + t * 1.4) % 1
            obj.location = (jitter[0] * p, jitter[1] * p, 1.2 - p * 4 + u * 4)
            obj.scale = [0.15 + 0.7 * p * (1 - p) * 3] * 3
        s.add("ball", "#ffb347", glow=3.0, move=trail)
    for _ in range(150):
        def fall(obj, t, u, at, size, turn, speed=rng.uniform(1, 4)):
            obj.location = (at.x, at.y, (at.z - t * speed) % 22 - 6)
        d = rng.uniform(0.04, 0.12)
        s.add("ball", TEXT, (rng.uniform(-9, 9), rng.uniform(2, 12), rng.uniform(0, 22)), (d, d, d), glow=2.0, move=fall)


def clock(s, rng):
    floor(s)
    face = (math.pi / 2, 0, 0)
    s.add("cylinder", mix(TEXT, BG, 0.1), (0, 0, 4), (6, 6, 0.4), face)
    s.add("ring", ACCENT, (0, -0.25, 4), (6.1, 6.1, 6.1), face, glow=0.4)
    for h in range(12):
        a = h * TAU / 12
        s.add("cube", SECOND, (2.5 * math.sin(a), -0.3, 4 + 2.5 * math.cos(a)), (0.16, 0.1, 0.55), (0, a, 0))
    for length, speed, width in ((1.5, 0.35, 0.26), (2.2, 2.6, 0.15)):
        def hand(obj, t, u, at, size, turn, length=length, speed=speed):
            a = t * speed
            obj.location = (math.sin(a) * length / 2, -0.45, 4 + math.cos(a) * length / 2)
            obj.rotation_euler = (0, a, 0)
        s.add("cube", BG if speed < 1 else ACCENT, size=(width, 0.1, length), move=hand)
    for i in range(3):
        s.add("ring", SECOND, (0, 0.6, 4), (7.5 + i * 1.6,) * 3, face, glow=0.5, move=spin(0.15 * (i + 1), 1))


def water(s, rng):
    s.add("cylinder", mix(SECOND, BG, 0.4), (0, 0, -1.4), (60, 60, 0.4))
    for x in range(-14, 15):
        for y in range(-8, 18):
            def wave(obj, t, u, at, size, turn):
                obj.location = (at.x, at.y, 0.45 * math.sin(at.x * 0.9 + t * 2.2) + 0.3 * math.sin(at.y * 0.7 + t * 1.6) - 0.4)
            s.add("ball", mix(SECOND, ACCENT, rng.random() * 0.25), (x * 0.62, y * 0.62, 0), (0.7, 0.7, 0.7), move=wave)
    def rock(obj, t, u, at, size, turn):
        obj.location = at + Vector((u * 2 - 1, 0, 0.25 * math.sin(t * 2.2)))
        obj.rotation_euler = (0, 0.12 * math.sin(t * 1.7), 0)
    s.add("cube", TEXT, (0, 0.5, 0.7), (3.2, 1.2, 0.7), move=rock)
    s.add("cylinder", BG, (0, 0.5, 2.2), (0.15, 0.15, 2.4), move=rock)
    s.add("cone", ACCENT, (0.55, 0.5, 2.5), (1.5, 0.12, 2.0), move=rock)


def mountains(s, rng):
    floor(s)
    for _ in range(22):
        h = rng.uniform(2.5, 7)
        x, y = rng.uniform(-9, 9), rng.uniform(0, 11)
        s.add("cone", mix(SECOND, BG, rng.random() * 0.5), (x, y, h / 2), (h * 1.2, h * 1.2, h))
        if h > 4.5:
            s.add("cone", TEXT, (x, y, h * 0.87), (h * 0.32, h * 0.32, h * 0.27))
    s.add("ball", ACCENT, (3, 12, 6), (3, 3, 3), glow=2.5, move=bob(1.2, 0.5))
    for i in range(12):
        def drift(obj, t, u, at, size, turn, speed=rng.uniform(0.3, 0.9)):
            obj.location = ((at.x + t * speed + 8) % 16 - 8, at.y, at.z)
        s.add("ball", TEXT, (rng.uniform(-8, 8), rng.uniform(-1, 6), rng.uniform(5.5, 9)), (1.8, 0.9, 0.6), move=drift)


def trees(s, rng):
    floor(s, mix("#4f7c59", BG, 0.35))
    for i in range(45):
        x, y = rng.uniform(-7, 7), rng.uniform(-2.5, 10)
        if (abs(x) < 1.2 and y < 1) or rng.random() > D + 0.1:
            continue
        h = rng.uniform(1.4, 3.2)
        def sway(obj, t, u, at, size, turn, phase=rng.uniform(0, TAU)):
            obj.rotation_euler = (0, 0.05 * math.sin(t * 1.8 + phase), 0)
        s.add("cylinder", "#7a5230", (x, y, h * 0.2), (0.28, 0.28, h * 0.4))
        green = mix("#2f7d4f", ACCENT, rng.random() * 0.2)
        for level in range(3):
            s.add("cone", green, (x, y, h * 0.5 + level * h * 0.22), (h * (0.8 - level * 0.18),) * 2 + (h * 0.42,), move=sway)
    for _ in range(30):
        s.add("ball", ACCENT, (rng.uniform(-5, 5), rng.uniform(-2, 6), rng.uniform(0.5, 5)), (0.09, 0.09, 0.09),
              glow=3.0, move=bob(0.4, rng.uniform(1, 2), rng.uniform(0, TAU)))


def people(s, rng):
    floor(s)
    spots = [(x * 1.6 + (y % 2) * 0.8, y * 1.7) for x in range(-3, 3) for y in range(0, 5)]
    for i, (x, y) in enumerate([(0, -1.5)] + [p for p in spots if rng.random() < D + 0.15]):
        color = ACCENT if i == 0 else rng.choice((SECOND, mix(SECOND, TEXT, 0.4), mix(SECOND, BG, 0.2)))
        hop = bob(0.14, 3.2, rng.uniform(0, TAU))
        k = 1.35 if i == 0 else 1.0
        s.add("cylinder", color, (x, y, 0.95 * k), (0.75 * k, 0.75 * k, 1.5 * k), move=hop)
        s.add("ball", color, (x, y, 1.7 * k), (0.75 * k,) * 3, move=hop)
        s.add("ball", mix(TEXT, "#f0c8a0", 0.5), (x, y, 2.3 * k), (0.68 * k,) * 3, move=hop)


def orbits(s, rng):
    s.add("ball", ACCENT, (0, 0, 3.5), (2.4, 2.4, 2.4), glow=0.6, move=bob(0.2, 1.4))
    for i in range(46):
        radius, d = rng.uniform(2.2, 6.5), rng.uniform(0.18, 0.7)
        s.add(rng.choice(("ball", "cube", "ring")), rng.choice((SECOND, TEXT, ACCENT)), size=(d, d, d),
              turn=(rng.random() * 3, rng.random() * 3, 0),
              move=orbit(radius, rng.uniform(0.3, 1.1) * rng.choice((-1, 1)), rng.uniform(0, TAU), rng.uniform(0.5, 7), rng.uniform(-0.3, 0.3)))


def blocks(s, rng):
    floor(s)
    for x in range(-6, 7):
        for y in range(-4, 9):
            def pulse(obj, t, u, at, size, turn):
                h = 0.6 + 1.4 * (1 + math.sin(math.hypot(at.x, at.y - 2) * 1.1 - t * 3))
                obj.scale, obj.location = (size.x, size.y, h), (at.x, at.y, h / 2)
            f = (x + y + 10) % 3
            s.add("cube", (SECOND, mix(SECOND, BG, 0.4), mix(SECOND, ACCENT, 0.5))[f], (x * 1.05, y * 1.05, 0.5), (0.9, 0.9, 1), move=pulse)


def tunnel(s, rng):
    for i in range(22):
        def come(obj, t, u, at, size, turn, i=i):
            y = (i * 1.8 - t * 5) % 39.6 - 7
            obj.location = (0, y, 3.5)
            obj.rotation_euler = (math.pi / 2, t * 0.4 + i * 0.25, 0)
        s.add("ring", (ACCENT, SECOND, TEXT)[i % 3], size=(9, 9, 9), glow=1.2, move=come)
    for _ in range(90):
        def rush(obj, t, u, at, size, turn, speed=rng.uniform(6, 14)):
            obj.location = (at.x, (at.y - t * speed) % 36 - 7, at.z)
        s.add("cube", rng.choice((ACCENT, TEXT)), (rng.uniform(-4, 4), rng.uniform(0, 36), rng.uniform(0, 7)),
              (0.05, 0.8, 0.05), glow=2.0, move=rush)


def cog(s, cx, cz, r, teeth, speed, color, glow=0.0):
    face = (math.pi / 2, 0, 0)
    s.add("cylinder", color, (cx, 0, cz), (r * 2, r * 2, 0.6), face, glow=glow)
    s.add("cylinder", mix(color, BG, 0.55), (cx, -0.05, cz), (r * 1.2, r * 1.2, 0.7), face)
    def spoke(obj, t, u, at, size, turn, base=0.0):
        obj.rotation_euler = (0, -(base + t * speed), 0)
    s.add("cube", color, (cx, -0.3, cz), (r * 1.1, 0.3, 0.28), move=spoke)
    s.add("cube", color, (cx, -0.3, cz), (r * 1.1, 0.3, 0.28), (0, -math.pi / 2, 0), move=lambda o, t, u, a, z, tn: spoke(o, t, u, a, z, tn, math.pi / 2))
    for k in range(teeth):
        def tooth(obj, t, u, at, size, turn, k=k):
            a = k * TAU / teeth + t * speed
            obj.location = (cx + (r + 0.2) * math.cos(a), 0, cz + (r + 0.2) * math.sin(a))
            obj.rotation_euler = (0, -a, 0)
        s.add("cube", color, size=(0.55, 0.6, min(1.0, TAU * r / teeth * 0.5)), move=tooth)


def gears(s, rng):
    floor(s)
    cog(s, -2.4, 4.6, 2.3, 14, 0.45, SECOND)
    cog(s, 1.9, 4.0, 1.7, 10, -0.63, ACCENT)
    cog(s, 0.9, 7.3, 1.2, 7, 0.9, mix(SECOND, TEXT, 0.4))
    cog(s, 4.6, 6.9, 0.9, 5, -1.25, mix(ACCENT, TEXT, 0.3))
    for _ in range(18):
        s.add("cube", TEXT, (rng.uniform(-6, 6), rng.uniform(-1, 3), rng.uniform(0.6, 9)), (0.16, 0.16, 0.16),
              (rng.random(), rng.random(), 0), glow=1.5, move=bob(0.5, rng.uniform(1, 2), rng.uniform(0, TAU)))


def bulb(s, rng):
    floor(s)
    s.add("ball", ACCENT, (0, 0, 5.2), (4.2, 4.2, 4.2), glow=1.4, move=bob(0.12, 1.6))
    for i, h in enumerate((0, 0.5, 1.0)):
        s.add("cylinder", mix(TEXT, BG, 0.3 + h * 0.2), (0, 0, 2.9 - h * 0.9), (1.7 - i * 0.2, 1.7 - i * 0.2, 0.4))
    for k in range(14):
        a = k * TAU / 14
        def ray(obj, t, u, at, size, turn, a=a, k=k):
            d = 3.6 + 0.5 * math.sin(t * 4 + k)
            obj.location = (d * math.cos(a), 0, 5.2 + d * math.sin(a))
        s.add("cube", TEXT, size=(0.75, 0.16, 0.16), turn=(0, -a, 0), glow=2.5, move=ray)
    for _ in range(40):
        d = rng.uniform(0.08, 0.2)
        s.add("ball", rng.choice((SECOND, TEXT, ACCENT)), (rng.uniform(-6, 6), rng.uniform(-1, 4), rng.uniform(1, 10)), (d, d, d),
              glow=2.0, move=bob(0.6, rng.uniform(1, 2.5), rng.uniform(0, TAU)))


def shield(s, rng):
    floor(s)
    def sway(obj, t, u, at, size, turn):
        obj.location = at + Vector((0, 0, 0.15 * math.sin(t * 1.4)))
    for sign in (-1, 1):
        s.add("cube", TEXT, (sign * 0.2, 1.0, 5.2), (0.38, 0.22, 7.2), (0, sign * 0.75, 0), move=sway)
        s.add("cube", ACCENT, (sign * 2.5, 1.0, 2.9), (1.8, 0.3, 0.32), (0, sign * 0.75, 0), move=sway)
    s.add("cube", SECOND, (0, 0, 5.4), (4.2, 0.7, 2.4), move=sway)
    s.add("cone", SECOND, (0, 0, 3.0), (4.2, 0.7, 3.0), (math.pi, 0, 0), move=sway)
    s.add("cube", ACCENT, (0, -0.4, 5.4), (3.4, 0.3, 1.7), move=sway)
    s.add("cone", ACCENT, (0, -0.4, 3.3), (3.4, 0.3, 2.4), (math.pi, 0, 0), move=sway)
    for i in range(3):
        s.add("ring", TEXT, (0, 0, 4.4), (8 + i * 1.5,) * 3, (math.pi / 2, 0, 0), glow=0.4, move=spin(0.2 + 0.1 * i, 1))


def heart(s, rng):
    floor(s)
    def beat(obj, t, u, at, size, turn):
        p = 1 + 0.1 * max(0, math.sin(t * 5.5)) ** 2 * 2
        obj.scale = size * p
        obj.location = (at.x * p, at.y, 4.2 + (at.z - 4.2) * p)
    pink = ACCENT
    s.add("cube", pink, (0, 0, 3.6), (3.4, 2.6, 3.4), (0, math.pi / 4, 0), glow=0.3, move=beat)
    s.add("ball", pink, (-1.2, 0, 4.8), (3.4, 2.6, 3.4), glow=0.3, move=beat)
    s.add("ball", pink, (1.2, 0, 4.8), (3.4, 2.6, 3.4), glow=0.3, move=beat)
    for i in range(3):
        def pulse(obj, t, u, at, size, turn, off=i / 3):
            p = (t * 0.7 + off) % 1
            obj.scale = [4 + 7 * p] * 3
            obj.location = (0, 0.3, 4.2)
        s.add("ring", SECOND, size=(4, 4, 4), turn=(math.pi / 2, 0, 0), glow=0.8, move=pulse)
    for _ in range(36):
        d = rng.uniform(0.25, 0.5)
        s.add("ball", rng.choice((SECOND, TEXT)), size=(d, d * 0.7, d), move=orbit(rng.uniform(3.5, 7), rng.uniform(0.3, 0.9), rng.uniform(0, TAU), 4.2, rng.uniform(-0.3, 0.3)))


def screen(s, rng):
    floor(s)
    def sway(obj, t, u, at, size, turn):
        obj.location = at + Vector((0, 0, 0.1 * math.sin(t * 1.3)))
    s.add("cube", mix(TEXT, BG, 0.2), (0, 0.2, 4.7), (8.4, 0.5, 5.6), move=sway)
    s.add("cube", BG, (0, -0.1, 4.7), (7.7, 0.3, 4.9), move=sway)
    s.add("cylinder", mix(TEXT, BG, 0.3), (0, 0.3, 1.5), (1.2, 1.2, 1.4), move=None)
    s.add("cube", mix(TEXT, BG, 0.3), (0, 0.3, 0.8), (4, 1.6, 0.3))
    for r in range(7):
        w = rng.uniform(2, 6.2)
        x0 = -3.5 + w / 2 + (0.8 if r % 3 == 1 else 0)
        def type_(obj, t, u, at, size, turn, r=r, w=w):
            p = min(max((t - r * 0.2) / 0.6, 0), 1)
            obj.scale = (max(w * p, 0.01), size.y, size.z)
            obj.location = (at.x - w / 2 + w * p / 2, at.y, at.z + 0.1 * math.sin(t * 1.3))
        s.add("cube", (ACCENT, SECOND, TEXT)[r % 3], (x0, -0.35, 6.7 - r * 0.62), (w, 0.1, 0.24), move=type_)
    s.add("cube", TEXT, (3.6, -0.35, 2.7), (0.28, 0.1, 0.5), glow=2.5,
          move=lambda o, t, u, a, z, tn: setattr(o, "hide_render", int(t * 2) % 2 == 0))
    for _ in range(26):
        s.add(rng.choice(("cube", "ball", "ring")), rng.choice((SECOND, ACCENT, TEXT)), (rng.uniform(-8, 8), rng.uniform(-2, 3), rng.uniform(0.5, 10)),
              (0.4, 0.4, 0.4), (rng.random(), rng.random(), 0), glow=1.2, move=bob(0.5, rng.uniform(1, 2.5), rng.uniform(0, TAU)))


PROPS = {"coins": ("cylinder", "#f2c14e", (0.7, 0.7, 0.1)), "globe": ("ball", SECOND, (0.55, 0.55, 0.55)),
         "city": ("cube", SECOND, (0.45, 0.45, 0.9)), "rocket": ("cone", ACCENT, (0.4, 0.4, 0.9)),
         "clock": ("ring", TEXT, (1.0, 1.0, 1.0)), "water": ("ball", SECOND, (0.5, 0.5, 0.5)),
         "mountains": ("cone", SECOND, (0.7, 0.7, 0.8)), "trees": ("cone", "#2f7d4f", (0.6, 0.6, 0.9)),
         "people": ("ball", TEXT, (0.45, 0.45, 0.45)), "gears": ("ring", SECOND, (1.1, 1.1, 1.1)),
         "bulb": ("ball", ACCENT, (0.5, 0.5, 0.5)), "shield": ("cube", SECOND, (0.55, 0.15, 0.7)),
         "heart": ("ball", ACCENT, (0.5, 0.4, 0.5)), "screen": ("cube", SECOND, (0.7, 0.1, 0.5))}


def props(s, theme, rng):
    """A few small pieces of the video's theme floating through any other set, so every scene reads as on topic."""
    kind, color, size = PROPS[theme]
    for _ in range(9):
        s.add(kind, color, (rng.uniform(-6, 6), rng.uniform(-3, 2), rng.uniform(1.5, 10)), size,
              (rng.random() * 2, rng.random() * 2, 0), glow=0.6 if theme in ("bulb", "heart") else 0.0,
              move=orbit(rng.uniform(5, 9), rng.uniform(0.15, 0.4) * rng.choice((-1, 1)), rng.uniform(0, TAU), rng.uniform(1.5, 10)) if theme in ("globe", "clock", "gears") else bob(0.7, rng.uniform(0.8, 2), rng.uniform(0, TAU)))


BUILD = {"globe": globe, "city": city, "coins": coins, "rocket": rocket, "clock": clock, "water": water,
         "mountains": mountains, "trees": trees, "people": people, "orbit": orbits, "blocks": blocks, "tunnel": tunnel,
         "gears": gears, "bulb": bulb, "shield": shield, "heart": heart, "screen": screen}

SEED, THEME = plan.get("seed", 0), plan.get("theme")
BASE = (ACCENT, SECOND)
sets, VARY = [], []
for i, sc in enumerate(plan["scenes"]):
    s = Set(f"s{i}")
    subject, rng = sc.get("subject", "orbit"), random.Random(f"{SEED}-{sc.get('subject')}-{i}")
    var = random.Random(f"{SEED}-vary-{i}")  # same words in another video still look different
    D = var.uniform(0.55, 1.0)  # how full the set is
    VARY.append({"yaw": var.uniform(-0.3, 0.3), "height": var.uniform(-1.0, 2.0), "dist": var.uniform(-2.0, 3.0)})
    ACCENT, SECOND = BASE[::-1] if var.random() < 0.35 else BASE
    ROLES = {"text": TEXT, "accent": ACCENT, "secondary": SECOND, "dots": mix(BG, TEXT, 0.22)}
    if LOOK == "marker":
        looks.marker(s, subject, rng, lambda role: material(ROLES[role]))
    else:
        BUILD[subject](s, rng)
        if LOOK == "blocks":
            looks.blocks_backdrop(s, rng, lambda kind, role, at, size, move: s.add(kind, ROLES[role], at, size, move=move))
        if THEME in PROPS and THEME != subject:
            props(s, THEME, rng)
    sets.append(s)
ACCENT, SECOND = BASE

world = bpy.data.worlds.new("w")
scene.world = world
if not world.node_tree:
    world.use_nodes = True
world.node_tree.nodes["Background"].inputs["Color"].default_value = linear(BG)
for name, energy, angle, color in (("key", 3.0, (0.75, 0.25, 0.5), "#fff4e6"), ("fill", 1.1, (1.2, -0.5, -0.9), "#cfe4ff")):
    sun = bpy.data.lights.new(name, "SUN")
    sun.energy, sun.color, sun.angle = energy, linear(color)[:3], 0.2
    obj = bpy.data.objects.new(name, sun)
    obj.rotation_euler = angle
    scene.collection.objects.link(obj)

cam = bpy.data.objects.new("cam", bpy.data.cameras.new("cam"))
cam.data.lens, cam.data.sensor_fit, cam.data.sensor_height = 40, "VERTICAL", 36
scene.collection.objects.link(cam)
scene.camera = cam


def aim(move, u, vary):
    """Every shot drifts, so nothing sits still; the style's camera move decides how. `vary` is this scene's own angle."""
    yaw, dist, height = vary["yaw"] - 0.12 + 0.24 * u, 19.0 + vary["dist"], 7.0 + vary["height"]
    if move == "orbit":
        yaw = vary["yaw"] - 0.5 + u
    elif move == "push-in":
        dist = 21 + vary["dist"] - 5 * u
    elif move == "pull-out":
        dist = 16 + vary["dist"] + 5 * u
    elif move in ("pan-left", "pan-right"):
        yaw = (0.3 - 0.6 * u) * (1 if move == "pan-left" else -1)
    if LOOK != "3d":
        slide = {"pan-left": 0.8, "pan-right": -0.8}.get(move, 0.0) * (0.5 - u)
        cam.data.ortho_scale = 19.2 * (1 - 0.07 * u)  # always drifting: a still frame fails the freeze check
        if LOOK == "marker":
            cam.location, cam.rotation_euler = (slide, -30, 0), (math.pi / 2, 0, 0)
        else:  # a slight look down, so floors read as ground
            cam.location = (slide, -30, 3.0 + 30 * math.tan(0.16))
            cam.rotation_euler = (math.pi / 2 - 0.16, 0, 0)
        return
    target = Vector((0, 0.5, 3.6))
    cam.location = (dist * math.sin(yaw), -dist * math.cos(yaw), height)
    cam.rotation_euler = (target - cam.location).to_track_quat("-Z", "Y").to_euler()


r = scene.render
if LOOK == "3d":
    r.engine = "BLENDER_EEVEE"
    scene.eevee.taa_render_samples = job["samples"]
else:  # flat colour, straight-on: no lights, no perspective
    r.engine = "BLENDER_WORKBENCH"
    shading = scene.display.shading
    shading.light, shading.color_type, shading.background_type = "FLAT", "MATERIAL", "WORLD"
    world.color = linear(BG)[:3]
    if LOOK == "flat":
        shading.show_object_outline, shading.object_outline_color = True, linear(TEXT)[:3]
    cam.data.type, cam.data.ortho_scale = "ORTHO", 19.2
scene.view_settings.view_transform = "Standard"
r.resolution_x, r.resolution_y, r.resolution_percentage = plan["width"], plan["height"], job["scale"]
r.image_settings.file_format, r.image_settings.quality = "JPEG", 92

count = round(plan["duration_s"] * FPS)
only = set(job.get("only") or range(1, count + 1))
shown = None
for n in range(1, count + 1):
    if n not in only:
        continue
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
    aim(sc["camera"], u, VARY[i])
    r.filepath = str(Path(job["frames_dir"]) / f"{n:05d}.jpg")
    bpy.ops.render.render(write_still=True)
