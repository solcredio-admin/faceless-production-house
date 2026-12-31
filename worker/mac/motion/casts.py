"""Inside Blender: one presenter and one world per channel look, acting on word-timed beats beside the topic's picture.

3d: a workshop robot in a neon maker lab (CH01). flat: a papercraft analyst in a paper city (CH02). marker: a glowing stick-figure
astronaut on an observatory deck (CH03). blocks: an archivist in a candlelit map room (CH04). clay: a soft clay thinker with a visible
brain and a thought cloud (CH05). Every world shares the same acting (poses.host), beats and shot names; each has its own model, set,
lights, finish for the topic's objects and way of moving the camera. Primitives only."""
import math

import bmesh
import bpy
from mathutils import Matrix, Vector

import poses
from characters import BROWS, MOODS, SQUASH, _blink_scale, _linear, _make_empty, is_talking

TAU, RAD = math.tau, math.radians


def mix(a, b, f):
    return "#" + "".join(f"{round(int(a[i:i + 2], 16) * (1 - f) + int(b[i:i + 2], 16) * f):02x}" for i in (1, 3, 5))


class Kit:
    """Adds parts to one collection. moves: what the set does by itself, as move(obj, t, at, size)."""
    boxes = {}

    def __init__(self, group, mesh_for, material):
        self.group, self.mesh_for, self.material, self.moves = group, mesh_for, material, []

    def add(self, kind, color, at, size, rot=(0, 0, 0), glow=0.0, rough=0.7, parent=None, move=None):
        return self.link(self.box(size) if kind == "box" else self.mesh_for(kind), color, at, size, rot, glow, rough, parent, move)

    def link(self, data, color, at, size=(1, 1, 1), rot=(0, 0, 0), glow=0.0, rough=0.7, parent=None, move=None):
        obj = bpy.data.objects.new("part", data)
        self.group.objects.link(obj)
        obj.material_slots[0].link = "OBJECT"
        obj.material_slots[0].material = self.material(color, glow, rough)
        obj.location, obj.scale, obj.rotation_euler, obj.parent = at, size, rot, parent
        if move:
            self.moves.append((obj, move, Vector(at), Vector(size)))
        return obj

    def empty(self, at=(0, 0, 0), parent=None, rot=(0, 0, 0)):
        return _make_empty(self.group, "joint", at, rot, parent)

    @classmethod
    def box(cls, size, soft=0.16):
        """A cube with edges rounded for its real size, so a long plank and a dice both look machined."""
        key = tuple(round(v, 2) for v in size)
        if (key, soft) not in cls.boxes:
            bm, real = bmesh.new(), [max(v, 0.01) for v in size]
            bmesh.ops.create_cube(bm, size=1)
            for v in bm.verts:
                v.co = [c * r for c, r in zip(v.co, real)]
            bmesh.ops.bevel(bm, geom=bm.edges[:], offset=min(soft, 0.24 * min(real)), segments=2, profile=0.5, affect="EDGES")
            for v in bm.verts:
                v.co = [c / r for c, r in zip(v.co, real)]
            for f in bm.faces:
                f.smooth = len(f.verts) == 4 and f.calc_area() < 0.2
            mesh = bpy.data.meshes.new("box")
            bm.to_mesh(mesh)
            bm.free()
            mesh.materials.append(None)
            cls.boxes[key, soft] = mesh
        return cls.boxes[key, soft]

    def cut(self, points, color, at, depth=0.08, **kw):
        """A flat shape cut out of card: points are (x, z), seen from the front."""
        n = len(points)
        mesh = bpy.data.meshes.new("cut")
        verts = [(x, y, z) for y in (-depth / 2, depth / 2) for x, z in points]
        mesh.from_pydata(verts, [], [tuple(range(n)), tuple(range(2 * n - 1, n - 1, -1))] + [(i, i + n, (i + 1) % n + n, (i + 1) % n) for i in range(n)])
        mesh.materials.append(None)
        return self.link(mesh, color, at, **kw)

    def wire(self, points, color, at, width=0.03, **kw):
        """A bent tube through (x, y, z) points."""
        curve = bpy.data.curves.new("wire", "CURVE")
        curve.dimensions, curve.bevel_depth, curve.bevel_resolution, curve.use_fill_caps, curve.resolution_u = "3D", width, 2, True, 6
        line = curve.splines.new("NURBS")
        line.points.add(len(points) - 1)
        for p, xyz in zip(line.points, points):
            p.co = (*xyz, 1)
        line.use_endpoint_u = True
        curve.materials.append(None)
        return self.link(curve, color, at, **kw)

    def lamp(self, kind, at, energy, color, size, aim=None):
        data = bpy.data.lights.new("lamp", kind)
        data.energy, data.color = energy, _linear(color)[:3]
        setattr(data, "size" if kind == "AREA" else "shadow_soft_size", size)
        obj = bpy.data.objects.new("lamp", data)
        obj.location = at
        if aim:
            obj.rotation_euler = (Vector(aim) - Vector(at)).to_track_quat("-Z", "Y").to_euler()
        self.group.objects.link(obj)
        return data


def star(n, outer, inner, flat=0.5):
    """A gear, a sun or a star: n teeth between two radii."""
    out = []
    for i in range(n):
        a, w = TAU * i / n, TAU / n
        out += [(r * math.cos(a + w * f), r * math.sin(a + w * f)) for r, f in ((inner, -0.5), (outer, -0.5 * flat), (outer, 0.5 * flat))]
    return out


def blob(rx, rz, seed, n=28, rough=0.12):
    """A soft uneven outline: hills, continents, stains."""
    return [(rx * k * math.cos(a), rz * k * math.sin(a)) for a, k in
            ((TAU * i / n, 1 + rough * (math.sin(2 * TAU * i / n + seed) + 0.7 * math.sin(3 * TAU * i / n + seed * 2.3))) for i in range(n))]


def cloud(w, h):
    """A cartoon cloud outline: the upper edge of three circles over a flat base."""
    def top(x):
        return max(math.sqrt(max(r * r - (x - cx) ** 2, 0)) * k for cx, r, k in ((-0.28, 0.22, 2.4), (0.03, 0.28, 3.4), (0.32, 0.18, 2.6)))
    xs = [-0.5 + i / 36 for i in range(37)]
    return [(-w / 2, -0.06 * h), (w / 2, -0.06 * h)] + [(x * w, top(x) * h) for x in reversed(xs)]


# ---------------------------------------------------------------- the presenter: joints every model has, moved the same way

def presenter(gesture, t):
    """The Host's acting for heads twice as big: a raised hand stays beside the head, never in front of the face or inside it."""
    *body, l_swing, l_out, l_bend, r_swing, r_out, r_bend = poses.host(gesture, t)
    if gesture == "facepalm":
        body[3] = 0.2  # a deeper bow hides the face under a hat
    if gesture in ("think", "facepalm"):
        r_swing, r_out, r_bend = (-1.35, 0.22, -1.75) if gesture == "think" else (-1.50, 0.20, -1.95)
    return (*body, l_swing, l_out + 0.5 * max(-1.7 - l_swing, 0), l_bend, r_swing, r_out + 0.5 * max(-1.7 - r_swing, 0), r_bend)


class Rig:
    """The joints of one presenter. side: 1 when the picture is on the right of the presenter, -1 when it is on the left."""

    def __init__(self, kit, at, hip, neck, side, turn=0.32):
        self.kit, self.side, self.hip = kit, side, hip
        self.root = kit.empty(at, rot=(0, 0, turn * side))
        self.body = kit.empty((0, 0, hip), self.root)
        self.head = kit.empty((0, 0, neck), self.body)
        self.arms, self.fingers, self.face, self.extra, self.stretch = [], [], None, None, 0.0
        self.pose = presenter if side > 0 else poses.mirrored(presenter)
        self.home = Vector(at)
        self.hover = 0.0

    def arm(self, x, z, upper, fore, width, color, hand, kind="cylinder", hand_size=0.3, cuff=None, glow=0.0, rough=0.7):
        """A shoulder and an elbow. Out first, then swing (YXZ): a raised arm still opens away from the face."""
        k = self.kit
        shoulder = k.empty((x, 0, z), self.body)
        shoulder.rotation_mode = "YXZ"
        elbow = k.empty((0, 0, -upper), shoulder)
        kw = {"glow": glow, "rough": rough}
        k.add(kind, color, (0, 0, -upper / 2), (width, width * 0.9, upper), parent=shoulder, **kw)
        k.add(kind, color, (0, 0, -fore / 2), (width * 0.92, width * 0.85, fore), parent=elbow, **kw)
        joint = "ball" if kind == "cylinder" else "faceted2"
        k.add(joint, color, (0, 0, 0), (width * 1.12,) * 3, parent=shoulder, **kw)
        k.add(joint, color, (0, 0, 0), (width * 1.04,) * 3, parent=elbow, **kw)
        if cuff:
            k.add(kind, cuff, (0, 0, -fore + 0.05), (width * 1.25, width * 1.2, 0.13), parent=elbow, rough=rough)
        k.add(joint, hand, (0, 0, -fore - hand_size * 0.35), (hand_size, hand_size * 0.85, hand_size * 1.05), parent=elbow, **kw)
        thumb = 1 if x < 0 else -1
        k.add("ball", hand, (thumb * hand_size * 0.45, -0.04, -fore - hand_size * 0.2), (hand_size * 0.38,) * 3, parent=elbow, **kw)
        self.fingers.append(k.add("ball", hand, (0, -0.03, -fore - hand_size * 1.05), (hand_size * 0.36, hand_size * 0.36, hand_size * 1.0), parent=elbow, **kw))
        self.arms.append((shoulder, elbow))

    def look(self, y, z, gap, eye, ink, brow, mouth, mouth_z, brow_z=0.27, glow=0.0, glint="#ffffff", white=None, ball=None):
        """Eyes, brows and a mouth on the front of the head, y in front of its centre. white: eyeballs behind the pupils.
        ball: (width, depth, height, centre z) of a round head, so each part sits on its curve."""
        def on(x, z):
            if not ball:
                return y
            w, d, h, middle = ball
            return -d / 2 * math.sqrt(max(1 - (2 * x / w) ** 2 - (2 * (z - middle) / h) ** 2, 0.05))
        k, parts = self.kit, {"eye": eye, "z": z, "gap": gap, "brow_z": z + brow_z}
        eye_y, brow_y, mouth_y = on(gap, z), on(gap, z + brow_z), on(0, mouth_z)
        kw = {"parent": self.head}
        if white:
            for x in (-gap, gap):
                k.add("ball", white, (x, eye_y + 0.03, z), (eye[0] * 2.0, 0.16, eye[1] * 1.75), rough=0.35, **kw)
        parts["eyes"] = [k.add("ball", ink, (x, eye_y - 0.03 - (0.05 if white else 0), z), (eye[0], 0.10, eye[1]), glow=glow, rough=0.35, **kw) for x in (-gap, gap)]
        parts["glints"] = [k.add("ball", glint, (x + eye[0] * 0.2, eye_y - 0.09 - (0.05 if white else 0), z + eye[1] * 0.2), (0.05, 0.03, 0.05), glow=0.8, **kw) for x in (-gap, gap)]
        parts["brows"] = [k.add("box", brow, (x, brow_y - 0.03, z + brow_z), (0.27, 0.09, 0.07), glow=glow, **kw) for x in (-gap, gap)]
        parts["open"] = k.add("ball", mouth, (0, mouth_y - 0.01, mouth_z), (0.24, 0.10, 0.1), glow=glow, rough=0.9, **kw)
        arc = [(0.17 * math.cos(math.pi * (1 + i / 6)), 0, 0.10 * math.sin(math.pi * (1 + i / 6)) + 0.05) for i in range(7)]
        parts["smile"] = k.wire(arc, mouth, (0, mouth_y - 0.03, mouth_z), width=0.026, glow=glow, rough=0.9, **kw)
        self.face = parts

    def act(self, t, time_s, beats, talking):
        now = beats[poses.beat_at(beats, t)[0]]
        gesture, emotion = now["gesture"], now["emotion"]
        lean, sway, rise, nod, tilt, turn, *arms = poses.acting(self.pose, beats, "gesture", t)
        # two rates that never line up read as syllables, one alone reads as a machine
        wave = abs(math.sin(time_s * 13.0) * 0.7 + math.sin(time_s * 7.3) * 0.3) if talking else 0.0
        self.root.location = self.home + Vector((0, 0, self.hover * math.sin(time_s * 1.7)))
        self.body.location, self.body.rotation_euler = (0, 0, self.hip + rise), (lean, sway + 0.02 * math.sin(time_s * 1.1), 0)
        squeeze = 1 + self.stretch * (0.5 * wave + 0.6 * math.sin(time_s * 2.6) + 4 * rise)
        self.body.scale = (1 / math.sqrt(squeeze), 1 / math.sqrt(squeeze), squeeze)
        away = {"point_prop": 0.22, "present": 0.2, "look_prop": 0.35}.get(gesture, -0.18)  # to the picture, else to the viewer
        self.head.rotation_euler = (nod, tilt, turn * 0.7 + away * self.side)
        for (shoulder, elbow), side, (swing, out, bend) in zip(self.arms, (1, -1), (arms[:3], arms[3:])):
            shoulder.rotation_euler, elbow.rotation_euler = (swing, side * out, 0), (bend, 0, 0)
        for finger, inner in zip(self.fingers, (self.side < 0, self.side > 0)):  # a fist with a finger out means something else
            finger.hide_render = not (inner and gesture.startswith("point"))
        f = self.face
        lid = _blink_scale(time_s) * SQUASH.get(emotion, 1.0)
        glance = 0.05 * self.side if gesture in ("point_prop", "present", "look_prop") else 0.012 * math.sin(time_s * 1.3)
        up, left, right = BROWS.get(emotion, (0.0, 0.0, 0.0))
        for x, eye, glint, brow, r in zip((-f["gap"], f["gap"]), f["eyes"], f["glints"], f["brows"], (left, right)):
            eye.scale.z, eye.location.x = f["eye"][1] * lid, x + glance
            glint.scale.z, glint.location.x = 0.05 * min(lid, 1), x + f["eye"][0] * 0.2 + glance
            brow.location.z, brow.rotation_euler = f["brow_z"] + up, (0, r, 0)
        aloud = wave > 0.18 or emotion == "surprised"
        f["open"].hide_render, f["smile"].hide_render = not aloud, aloud
        f["open"].scale = (0.30 - 0.08 * wave, 0.10, 0.08 + 0.20 * max(wave, 0.5 if emotion == "surprised" else 0))
        frown = emotion in ("worried", "ominous", "skeptical")
        f["smile"].scale = (1.25, 1, (-0.7 if frown else 1.25) * (0.3 if emotion == "thinking" else 1))
        if self.extra:
            self.extra(t, time_s, wave, now)


# ---------------------------------------------------------------- the worlds. Each returns (rig, light(time_s, lamp, glow))

def lab(kit, at, pic, wide):
    """CH01: a compact robot in a neon-blue maker lab."""
    add = kit.add
    add("box", "#16224a", (0, 3, -0.2), (44, 26, 0.4), rough=0.35)
    for i in range(-7, 8):
        add("cube", "#2563eb", (i * 2.0, 2, 0.01), (0.035, 24, 0.02), glow=0.9)
    for y in range(-4, 7, 2):
        add("cube", "#2563eb", (0, y, 0.01), (40, 0.035, 0.02), glow=0.9)
    add("cube", "#0b1533", (0, 7.4, 6), (44, 0.2, 16))
    for x in range(-8, 9):
        for z in range(4):
            tone = ("#1d3478", "#223d8c", "#1a2e6b")[(x * 5 + z * 3) % 3]
            add("box", tone, (x * 2.3, 7.1, 1.2 + z * 2.3), (2.2, 0.35, 2.2), rough=0.5)
    for z, color, power in ((8.3, "#38bdf8", 4.0), (0.35, "#38bdf8", 2.0)):
        add("cylinder", color, (0, 6.8, z), (0.12, 0.12, 40), (0, math.pi / 2, 0), glow=power)
    for x in (-4.4, 4.4, *((-10.5, 10.5) if wide else ())):
        add("cylinder", "#f472b6", (x, 6.75, 4.4), (0.14, 0.14, 7.4), glow=3.2)

    # gears that really mesh: the small one turns the other way, twice as fast
    for x, z, n, r, rate in ((-2.6, 6.3, 16, 1.15, 0.35), (-0.92, 6.9, 8, 0.62, -0.7)):
        def turn(obj, t, at, size, rate=rate, n=n):
            obj.rotation_euler = (0, t * rate + (math.pi / n if rate < 0 else 0), 0)
        kit.cut(star(n, r, r * 0.8), "#64748b", (x, 6.7, z), 0.3, rough=0.4, move=turn)
        add("cylinder", "#38bdf8", (x, 6.5, z), (r * 0.6, r * 0.6, 0.1), (math.pi / 2, 0, 0), glow=1.0)
    # bench with tools and jars behind the robot
    for x in (-3.4, *((-8.2, 6.6) if wide else ())):
        add("box", "#334a8f", (x, 4.6, 1.75), (4.2, 1.7, 0.22), rough=0.4)
        for dx in (-1.8, 1.8):
            add("box", "#22326b", (x + dx, 4.6, 0.85), (0.3, 1.4, 1.7))
        for i, (color, h) in enumerate((("#f97316", 0.9), ("#38bdf8", 0.6), ("#e2e8f0", 1.1), ("#f472b6", 0.5))):
            add("cylinder" if i % 2 else "box", color, (x - 1.4 + i * 0.85, 4.5, 1.86 + h / 2), (0.5, 0.5, h), glow=0.5 if i == 1 else 0, rough=0.4)
    # screens with live bars
    for x, z in ((2.7, 6.3), *(((8.0, 5.6), (-7.0, 5.8)) if wide else ())):
        add("box", "#0b1226", (x, 6.6, z), (2.9, 0.25, 1.9), rough=0.3)
        for i in range(6):
            def level(obj, t, at, size, i=i, z=z):
                h = 0.35 + 0.85 * abs(math.sin(t * (0.7 + 0.13 * i) + i * 1.3))
                obj.scale.z, obj.location.z = h, z - 0.75 + h / 2
            add("cube", ("#38bdf8", "#7dd3fc", "#f472b6")[i % 3], (x - 1.05 + i * 0.42, 6.42, z), (0.26, 0.05, 0.5), glow=1.5, move=level)
    # a crane arm that keeps working above the picture
    crane = kit.empty((4.0, 4.8, 9.2))
    fore = kit.empty((0, 0, -1.7), crane)
    add("cylinder", "#f97316", (0, 0, -0.85), (0.34, 0.34, 1.7), parent=crane, rough=0.4)
    add("ball", "#e2e8f0", (0, 0, -1.7), (0.55, 0.55, 0.55), parent=crane, rough=0.4)
    add("cylinder", "#f97316", (0, 0, -0.65), (0.26, 0.26, 1.3), parent=fore, rough=0.4)
    for s in (-1, 1):
        add("box", "#e2e8f0", (0.16 * s, 0, -1.5), (0.1, 0.2, 0.5), (0, -0.25 * s, 0), parent=fore)

    # the picture's projector pad
    add("cylinder", "#1e2f63", (pic.x, pic.y, 0.35), (3.7, 3.7, 0.7), rough=0.35)
    add("cylinder", "#0b1226", (pic.x, pic.y, 0.74), (3.3, 3.3, 0.1), rough=0.3)
    for r, z in ((3.75, 0.62), (3.0, 0.82)):
        add("ring", "#38bdf8", (pic.x, pic.y, z), (r, r, 1.6), glow=2.4)
    for i in range(3):
        def scan(obj, t, at, size, i=i):
            p = (t * 0.22 + i / 3) % 1
            obj.location.z = 0.9 + 3.9 * p
            obj.scale = size * (0.98 + 0.12 * p) if p < 0.96 else (0.001,) * 3
        add("hoop", "#38bdf8", (pic.x, pic.y, 1), (3.6, 3.6, 3), glow=1.3, move=scan)

    rig = Rig(kit, at, 1.0, 1.72, 1)
    white, trim, dark = "#e8eef9", "#f97316", "#0b1226"
    for x in (-0.48, 0.48):  # tracks
        add("box", "#1e293b", (x, 0, 0.32), (0.42, 1.25, 0.62), parent=rig.root)
        for y in (-0.36, 0.36):
            add("cylinder", "#94a3b8", (x * 1.42, y, 0.3), (0.38, 0.38, 0.1), (0, math.pi / 2, 0), parent=rig.root, rough=0.4)
    add("cylinder", "#64748b", (0, 0, 0.75), (0.5, 0.5, 0.6), parent=rig.root)
    add("box", white, (0, 0, 0.62), (1.42, 1.0, 1.28), parent=rig.body, rough=0.35)
    add("box", trim, (0, 0, 0.10), (1.48, 1.06, 0.22), parent=rig.body, rough=0.4)
    add("box", dark, (0, -0.5, 0.74), (0.86, 0.08, 0.56), parent=rig.body, rough=0.3)
    gauge = [add("cube", ("#38bdf8", "#7dd3fc", "#f472b6")[i % 3], (-0.27 + 0.18 * i, -0.56, 0.7), (0.11, 0.03, 0.2), glow=1.6, parent=rig.body) for i in range(4)]
    add("cylinder", "#64748b", (0, 0, 1.32), (0.36, 0.36, 0.3), parent=rig.body, rough=0.4)
    add("box", white, (0, 0, 0.10), (1.62, 1.12, 1.16), parent=rig.head, rough=0.35)
    add("box", dark, (0, -0.54, 0.10), (1.36, 0.10, 0.88), parent=rig.head, rough=0.25)
    for s in (-1, 1):
        add("cylinder", trim, (0.86 * s, 0, 0.1), (0.52, 0.52, 0.2), (0, math.pi / 2, 0), parent=rig.head, rough=0.4)
    add("cylinder", "#94a3b8", (0.42, 0.1, 0.9), (0.06, 0.06, 0.5), parent=rig.head)
    bulb = add("ball", "#f472b6", (0.42, 0.1, 1.2), (0.24, 0.24, 0.24), glow=2.0, parent=rig.head)
    rig.look(-0.60, 0.18, 0.34, (0.25, 0.32), "#5ad1ff", "#5ad1ff", "#5ad1ff", -0.17, 0.27, glow=2.2)
    for x in (-0.86, 0.86):
        rig.arm(x, 1.02, 0.62, 0.56, 0.24, "#94a3b8", trim, hand_size=0.36, cuff=white, rough=0.4)

    def extra(t, time_s, wave, now):
        for i, bar in enumerate(gauge):
            bar.scale.z = 0.10 + 0.34 * abs(math.sin(time_s * (2 + i) + i)) * (0.35 + wave)
        bulb.scale = (0.24 * (1 + 0.5 * wave),) * 3
    rig.extra = extra

    key = kit.lamp("AREA", (-3.5, -6.5, 7.5), 620, "#eaf2ff", 4.0, (0, 0.5, 2.6))
    rim = kit.lamp("POINT", (3.4, 4.6, 5.2), 420, "#38bdf8", 0.8)
    pink = kit.lamp("POINT", (-3.8, 3.6, 4.2), 260, "#f472b6", 0.8)

    def light(time_s, lamp, glow):
        crane.rotation_euler = (0, 0.35 * math.sin(time_s * 0.7), 0)
        fore.rotation_euler = (0, 0.5 + 0.4 * math.sin(time_s * 0.9 + 1), 0)
        key.energy, rim.energy, pink.energy = 620 * (0.25 + 0.75 * lamp), 420 * glow ** 0.5, 260 * glow ** 0.5
    return rig, light


def paper(kit, at, pic, wide):
    """CH02: a papercraft analyst in a green and gold city of cut card."""
    add, cut = kit.add, kit.cut
    add("cube", "#f3e9c8", (0, 2, -0.15), (44, 22, 0.3), rough=1)
    for i in range(12):  # the floor is a sheet of ledger paper
        add("cube", "#a7cfae", (0, -4.4 + i * 1.0, 0.005), (44, 0.05, 0.02), rough=1)
    add("cube", "#d9534f", (-3.3 if not wide else -9, 2, 0.008), (0.06, 22, 0.02), rough=1)
    add("cube", "#0d5a34", (0, 9.6, 6), (50, 0.2, 18), rough=1)

    def turn(obj, t, at, size):
        obj.rotation_euler = (0, t * 0.12, 0)
    sun = (2.2 if not wide else 5.5, 9.1, 8.2)
    cut(star(18, 2.3, 1.75, 0.15), "#e0a80d", sun, 0.1, rough=1, move=turn)
    add("cylinder", "#facc15", (sun[0], 8.95, sun[2]), (3.1, 3.1, 0.14), (math.pi / 2, 0, 0), glow=0.25, rough=1)
    span = 22 if wide else 9
    for i, (y, z, w, rate) in enumerate(((8.6, 9.6, 3.6, 0.25), (8.2, 7.6, 2.8, -0.18), (7.4, 8.9, 2.4, 0.32))):
        def drift(obj, t, at, size, rate=rate, i=i):
            obj.location.x = (i * 5 + t * rate + span / 2) % span - span / 2
        cut(cloud(w, w * 0.42), "#f7f1dc", (0, y, z), 0.1, rough=1, move=drift)
    # three cut-out skylines, darkest at the back, each building with a pale cut edge
    for row, (y, color, base) in enumerate(((8.0, "#14663c", 4.8), (6.8, "#1f8a50", 3.4), (5.6, "#38ad68", 2.1))):
        n = 17 if wide else 9
        for i in range(n):
            k = (i * 7 + row * 5) % 6
            w, h, x = 1.25, base + 0.42 * k, (i - n // 2) * 1.36 + 0.5 * (row % 2)
            top = [(w / 2, h), (0, h + 0.45), (-w / 2, h)] if k in (1, 4) else [(w / 2, h), (w / 2 - 0.25, h), (w / 2 - 0.25, h + 0.3), (-w / 2 + 0.25, h + 0.3), (-w / 2 + 0.25, h), (-w / 2, h)]
            cut([(-w / 2, 0), (w / 2, 0), *top], color, (x, y, 0), 0.14, rough=1)
            for r in range(int(h / 0.75) - 1):
                for c in (-0.3, 0.3):
                    lit = (i * 3 + r * 5 + row + (c > 0)) % 4 == 0
                    add("cube", "#facc15" if lit else mix(color, "#052e16", 0.4), (x + c, y - 0.09, h - 0.55 - r * 0.75), (0.26, 0.04, 0.36), glow=0.5 if lit else 0, rough=1)
    # coin stacks: they grow and shrink like a chart
    for i, (x, y, n) in enumerate(((-3.0, 3.2, 7), (-3.9, 3.5, 4), (2.9, 3.6, 6), (3.7, 3.1, 3), *(((-7.6, 3, 9), (7.2, 3.2, 8), (8.2, 3, 5)) if wide else ()))):
        for j in range(n):
            def bounce(obj, t, at, size, j=j, i=i):
                obj.location.z = at.z + 0.14 * j / 3 * (1 + math.sin(t * 1.6 + i * 1.3))
            add("cyl12", ("#facc15", "#e0a80d")[j % 2], (x + 0.05 * math.sin(j * 2.1), y, 0.12 + j * 0.22), (0.98, 0.98, 0.19), rough=0.8, move=bounce)

    def fly(obj, t, at, size):
        x = (t * 1.3) % (span + 4) - span / 2 - 2
        obj.location, obj.rotation_euler = (x, 4.2, 7.4 + 0.5 * math.sin(t * 1.1)), (0.5, 0.12 * math.cos(t * 1.1), 0)
    cut([(-0.75, 0.22), (0.85, 0), (-0.75, -0.22), (-0.5, 0)], "#fffaf0", (0, 4.2, 7.4), 0.05, rough=1, move=fly)
    # the picture stands on two giant coins
    for k, (r, z, color) in enumerate(((4.0, 0.2, "#e0a80d"), (3.6, 0.55, "#facc15"))):
        add("cyl12", color, (pic.x, pic.y, z), (r, r, 0.36), rough=0.9)
        add("cyl12", mix(color, "#ffffff", 0.35), (pic.x, pic.y, z + 0.17), (r * 0.9, r * 0.9, 0.06), rough=0.9)

    rig = Rig(kit, at, 1.18, 1.78, -1, turn=0.22)
    skin, suit, dark, cream = "#f0b98d", "#27477a", "#172e54", "#fffaf0"
    for x in (-0.27, 0.27):
        add("box", "#4b3a2a", (x, 0, 0.62), (0.38, 0.28, 1.2), parent=rig.root, rough=1)
        add("box", "#2b2118", (x, -0.1, 0.08), (0.44, 0.56, 0.18), parent=rig.root, rough=1)
    jacket = [(-0.60, 0), (0.60, 0), (0.72, 0.9), (0.52, 1.32), (-0.52, 1.32), (-0.72, 0.9)]
    cut([(x * 1.09, z * 1.05 - 0.04) for x, z in jacket], cream, (0, 0.1, 0), 0.30, parent=rig.body, rough=1)  # the pale edge of the card
    cut(jacket, suit, (0, 0, 0), 0.40, parent=rig.body, rough=1)
    cut([(0, 0.35), (0.27, 1.33), (-0.27, 1.33)], cream, (0, -0.21, 0), 0.06, parent=rig.body, rough=1)
    cut([(0, 0.42), (0.12, 0.62), (0.05, 1.16), (0.1, 1.3), (-0.1, 1.3), (-0.05, 1.16), (-0.12, 0.62)], "#facc15", (0, -0.26, 0), 0.05, parent=rig.body, rough=1)
    for s in (-1, 1):
        cut([(0.05 * s, 0.3), (0.40 * s, 0.86), (0.30 * s, 0.95), (0.40 * s, 1.33), (0.24 * s, 1.33)][::s], dark, (0, -0.24, 0), 0.07, parent=rig.body, rough=1)
    add("cyl12", "#facc15", (0.42, -0.24, 0.62), (0.2, 0.2, 0.06), (math.pi / 2, 0, 0), parent=rig.body)
    add("box", skin, (0, 0, 1.38), (0.34, 0.26, 0.3), parent=rig.body, rough=1)
    face = [(-0.42, -0.42), (-0.2, -0.56), (0.2, -0.56), (0.42, -0.42), (0.56, -0.05), (0.56, 0.42), (0.34, 0.60), (-0.34, 0.60), (-0.56, 0.42), (-0.56, -0.05)]
    cut([(x * 1.1, z * 1.1) for x, z in face], cream, (0, 0.12, 0.2), 0.34, parent=rig.head, rough=1)
    cut(face, skin, (0, 0, 0.2), 0.46, parent=rig.head, rough=1)
    hair = [(-0.62, 0.02), (-0.50, 0.30), (-0.12, 0.42), (0.42, 0.33), (0.52, 0.02), (0.62, 0.02), (0.64, 0.52), (0.40, 0.82), (-0.20, 0.86), (-0.60, 0.62)]
    cut(hair, "#3a2417", (0, -0.03, 0.22), 0.52, parent=rig.head, rough=1)
    for s in (-1, 1):
        add("ring", "#b8860b", (0.25 * s, -0.33, 0.24), (0.42, 0.42, 1.7), (math.pi / 2, 0, 0), parent=rig.head, glow=0.15, rough=0.5)
    add("cube", "#b8860b", (0, -0.34, 0.26), (0.10, 0.04, 0.04), parent=rig.head)
    cut([(-0.08, -0.1), (0.1, -0.1), (0, 0.12)], "#dd9c6c", (0, -0.27, 0.06), 0.12, parent=rig.head, rough=1)
    rig.look(-0.26, 0.24, 0.25, (0.14, 0.18), "#20160f", "#3a2417", "#7d2f2a", -0.17, 0.28)
    for x in (-0.74, 0.74):
        rig.arm(x, 1.14, 0.60, 0.52, 0.27, suit, skin, kind="box", hand_size=0.30, cuff=cream, rough=1)

    key = kit.lamp("AREA", (-4.5, -6.0, 9.0), 880, "#fff3d6", 2.2, (0, 1, 2.5))
    back = kit.lamp("AREA", (4.5, 1.5, 9.5), 420, "#ffe9a8", 3.0, (0, 7, 3.5))

    def light(time_s, lamp, glow):
        key.energy, back.energy = 880 * (0.2 + 0.8 * lamp), 420 * (0.4 + 0.6 * lamp)
    return rig, light


def deck(kit, at, pic, wide):
    """CH03: a glowing stick-figure astronaut on an observatory deck in deep violet space."""
    add = kit.add
    add("cube", "#07041a", (0, 24, 6), (90, 0.2, 60), glow=0.6)
    for i in range(110 if wide else 70):
        x, z = (i * 7.31 % 1 - 0.5) * (46 if wide else 22), i * 3.77 % 1 * 20 - 1

        def twinkle(obj, t, at, size, i=i):
            obj.scale = size * (0.75 + 0.35 * math.sin(t * (1.2 + i % 5 * 0.4) + i))
        s = 0.07 + 0.07 * (i % 3 == 0) + 0.08 * (i % 11 == 0)
        add("faceted", ("#ffffff", "#f9a8d4", "#c4b5fd")[i % 3], (x, 23, z), (s, s, s), glow=3.0, move=twinkle)
    for x, z, rx, rz, color in ((-4, 13, 7, 2.2, "#3b0764"), (5, 6, 6, 1.7, "#5b1482"), (-3, 5, 5, 1.2, "#2a0a5e")):
        kit.cut(blob(rx, rz, x), color, (x, 23.5, z), 0.05, glow=0.55)

    # a slow ringed planet and its moon
    planet = Vector((3.4 if not wide else 8.5, 19, 11.6))

    def turn(obj, t, at, size):
        obj.rotation_euler = (0.5, 0.35, t * 0.08)
    add("ball", "#a21caf", planet, (6, 6, 6), rough=0.9, glow=0.10)
    for r, color in ((8.6, "#f472b6"), (9.4, "#c084fc"), (10.2, "#f9a8d4")):
        add("ring", color, planet, (r, r, 1.4), (0.5, 0.35, 0), glow=0.9, move=turn)

    def orbit(obj, t, at, size):
        a = 2.4 + t * 0.12
        obj.location = planet + Vector((6.4 * math.cos(a), -1.5, 3.2 * math.sin(a)))
    add("ball", "#ddd6fe", planet, (1.1, 1.1, 1.1), glow=0.15, move=orbit)

    add("box", "#2a1a52", (0, 2.6, -0.2), (44, 12.5, 0.4), rough=0.3)
    for i in range(-8, 9):
        add("cube", "#f472b6" if i % 4 == 0 else "#6d28d9", (i * 1.7, 2.6, 0.01), (0.05, 12.4, 0.02), glow=1.6 if i % 4 == 0 else 0.7)
    # window: a low sill with blinking keys, two leaning ribs and an arch
    add("box", "#35206b", (0, 8.4, 0.75), (44, 0.9, 1.5), rough=0.4)
    add("cube", "#f472b6", (0, 7.9, 1.42), (44, 0.06, 0.08), glow=2.6)
    for i in range(42 if wide else 20):
        def blink(obj, t, at, size, i=i):
            obj.scale = size * (1.0 if math.sin(t * (1 + i % 4 * 0.7) + i * 2.1) > -0.2 else 0.45)
        add("cube", ("#f472b6", "#67e8f9", "#fde68a")[i % 3], ((i - (21 if wide else 10)) * 0.55, 7.92, 0.6 + 0.3 * (i % 2)), (0.24, 0.05, 0.13), glow=1.8, move=blink)
    for x in ((-10.5, -3.9, 3.9, 10.5) if wide else (-3.9, 3.9)):
        add("box", "#3f2780", (x, 8.4, 6), (0.55, 0.6, 14), (0, 0.10 * (1 if x < 0 else -1), 0), rough=0.4)
        add("cube", "#a78bfa", (x + (0.32 if x < 0 else -0.32), 8.05, 6), (0.05, 0.05, 13), (0, 0.10 * (1 if x < 0 else -1), 0), glow=1.6)
    # a brass telescope on its tripod
    scope = Vector((-3.2 if not wide else -7.4, 5.4, 0))
    for a in (0.3, 2.4, 4.5):
        add("cylinder", "#8b5cf6", scope + Vector((0.45 * math.cos(a), 0.45 * math.sin(a), 1.2)), (0.1, 0.1, 2.5), (0.36 * math.sin(a), -0.36 * math.cos(a), 0), rough=0.4)
    tube = kit.empty(scope + Vector((0, 0, 2.6)))
    for z, w, l, color in ((0.5, 0.62, 1.9, "#ede9fe"), (1.5, 0.76, 0.3, "#f472b6"), (-0.75, 0.42, 0.7, "#8b5cf6")):
        add("cylinder", color, (0, 0, z), (w, w, l), parent=tube, rough=0.35)

    # the picture floats inside two slow gyroscope rings
    for k, (r, rate) in enumerate(((4.7, 0.5), (5.1, -0.35))):
        def gyro(obj, t, at, size, k=k, rate=rate):
            obj.rotation_euler = (math.pi / 2 + 0.35 * math.sin(t * rate + k), 0.30 * math.cos(t * rate), 0)
        add("hoop", ("#f472b6", "#a78bfa")[k], (pic.x, pic.y + 0.4, pic.z), (r, r, r), glow=1.9, move=gyro)
    add("cylinder", "#35206b", (pic.x, pic.y, 0.2), (2.6, 2.6, 0.4), rough=0.35)
    add("ring", "#f472b6", (pic.x, pic.y, 0.42), (2.4, 2.4, 1.6), glow=2.2)

    rig = Rig(kit, at + Vector((0, 0, 0.25)), 1.25, 1.62, 1, turn=0.26)
    rig.hover = 0.10
    line, pink = "#f5f3ff", "#f472b6"
    legs = []
    for x in (-0.16, 0.16):
        hip = kit.empty((x, 0, 1.25), rig.root)
        knee = kit.empty((0, 0, -0.56), hip)
        for joint, length in ((hip, 0.56), (knee, 0.50)):
            add("cylinder", line, (0, 0, -length / 2), (0.15, 0.15, length), parent=joint, glow=0.75)
            add("ball", line, (0, 0, 0), (0.16, 0.16, 0.16), parent=joint, glow=0.75)
        add("box", pink, (0, -0.10, -0.56), (0.30, 0.50, 0.24), parent=knee, glow=0.25, rough=0.4)
        legs.append((hip, knee))
    add("cylinder", line, (0, 0, 0.55), (0.17, 0.17, 1.15), parent=rig.body, glow=0.75)
    add("box", "#7c3aed", (0, 0.28, 0.72), (0.66, 0.36, 0.86), parent=rig.body, rough=0.4)  # pack
    add("box", pink, (0, -0.10, 0.78), (0.34, 0.12, 0.26), parent=rig.body, glow=0.35)
    add("ball", line, (0, 0, 0.16), (1.12, 1.02, 1.12), parent=rig.head, glow=0.42, rough=0.5)
    add("ring", pink, (0, -0.05, 0.16), (1.36, 1.36, 2.2), (math.pi / 2, 0, 0), parent=rig.head, glow=1.8)
    add("cylinder", pink, (0, 0, -0.42), (0.52, 0.52, 0.14), parent=rig.head, glow=0.4)
    for s in (-1, 1):
        add("cylinder", "#7c3aed", (0.66 * s, 0, 0.16), (0.34, 0.34, 0.2), (0, math.pi / 2, 0), parent=rig.head, rough=0.4)
    add("cylinder", line, (0.66, 0, 0.62), (0.05, 0.05, 0.6), parent=rig.head, glow=0.6)
    tip = add("ball", pink, (0.66, 0, 0.95), (0.18, 0.18, 0.18), parent=rig.head, glow=2.4)
    rig.look(-0.50, 0.22, 0.20, (0.14, 0.23), "#1e1038", "#1e1038", "#1e1038", -0.08, 0.27, ball=(1.12, 1.02, 1.12, 0.16))
    for x in (-0.14, 0.14):
        rig.arm(x, 1.02, 0.60, 0.54, 0.14, line, pink, hand_size=0.27, glow=0.7)

    def extra(t, time_s, wave, now):
        for (hip, knee), s in zip(legs, (1, -1)):
            hip.rotation_euler = (-0.16 + 0.22 * s * math.sin(time_s * 1.5), 0.10 * s, 0)
            knee.rotation_euler = (0.30 + 0.18 * math.sin(time_s * 1.5 + s), 0, 0)
        tip.scale = (0.18 * (1 + 0.6 * wave),) * 3
    rig.extra = extra

    key = kit.lamp("AREA", (-3.5, -6.0, 7.0), 420, "#efe5ff", 3.5, (0, 0.5, 2.8))
    rim = kit.lamp("POINT", (3.6, 5.0, 6.0), 520, "#f472b6", 0.9)
    cool = kit.lamp("POINT", (-4.2, 4.0, 3.0), 260, "#8b5cf6", 0.9)

    def light(time_s, lamp, glow):
        tube.rotation_euler = (-0.75 + 0.06 * math.sin(time_s * 0.5), 0, 0.5 + 0.15 * math.sin(time_s * 0.4))
        key.energy, rim.energy, cool.energy = 420 * (0.25 + 0.75 * lamp), 520 * glow ** 0.5, 260 * glow ** 0.5
    return rig, light


def maproom(kit, at, pic, wide):
    """CH04: an archivist behind the table of a candlelit map room."""
    add, cut = kit.add, kit.cut
    add("cube", "#4a2c1a", (0, 3, -0.2), (44, 24, 0.4), rough=0.7)
    add("cube", "#3a2115", (0, 7.6, 6), (44, 0.2, 16), rough=0.9)
    for x in range(-9, 10):  # wainscot
        add("box", "#54301c", (x * 1.5, 7.4, 1.4), (1.36, 0.2, 2.5), rough=0.6)
    add("box", "#6b3f22", (0, 7.35, 2.8), (44, 0.4, 0.2), rough=0.5)
    # the great map: land, a route that draws itself, pins
    mx, mw = (0.9, 5.2) if not wide else (2.4, 10.5)
    add("box", "#7a4a26", (mx, 7.35, 6.5), (mw + 0.4, 0.16, 5.2), rough=0.5)
    add("cube", "#d9b981", (mx, 7.24, 6.5), (mw, 0.08, 4.8), rough=1)
    for i, (x, z, rx, rz) in enumerate(((-0.30, 1.0, 0.95, 0.75), (-0.22, -1.1, 0.6, 0.95), (0.14, 0.9, 0.7, 0.8), (0.18, -0.8, 0.75, 0.8), (0.38, 0.5, 0.6, 1.0))):
        cut(blob(rx * (1.6 if wide else 1), rz, i * 1.7 + 1, rough=0.2), "#a8763c", (mx + x * mw, 7.185 - 0.008 * i, 6.5 + z), 0.03, rough=1)
    for i in range(12):
        def dash(obj, t, at, size, i=i):
            obj.scale = size if (t * 2.2) % 16 > i else (0.001,) * 3
        p = i / 11
        add("cube", "#9f1d1d", (mx + (p - 0.5) * mw * 0.75, 7.12, 6.2 + 1.3 * math.sin(p * 3.0) - 0.6 * p), (0.24, 0.03, 0.08), (0, -0.9 * math.cos(p * 3.0), 0), move=dash)
    for p in (0.0, 1.0):
        add("ball", "#dc2626", (mx + (p - 0.5) * mw * 0.75, 7.05, 6.25 - 0.45 * p), (0.26, 0.2, 0.26), glow=0.3)
    # shelves of books on the left
    for sx in ((-3.5,) if not wide else (-10.5, -7.0, -3.9, 9.8)):
        add("box", "#2c180e", (sx, 7.2, 5.6), (2.7, 0.5, 6.4), rough=0.8)
        for row in range(4):
            add("box", "#7a4a26", (sx, 6.8, 3.0 + row * 1.5), (2.7, 0.9, 0.12), rough=0.6)
            for i in range(7):
                k = (i * 5 + row * 3) % 6
                h = 0.8 + 0.07 * k
                add("cube", ("#8c2f1b", "#b45309", "#3f5d4e", "#c69c5d", "#5b2333", "#2f4858")[k], (sx - 1.08 + i * 0.35, 6.7, 3.06 + row * 1.5 + h / 2), (0.28, 0.6, h),
                    (0, 0.14 if k == 5 else 0, 0), rough=0.7)
    # globe
    gx = 3.3 if not wide else 7.2
    add("cylinder", "#6b3f22", (gx, 5.2, 0.9), (0.24, 0.24, 1.8))
    add("cylinder", "#6b3f22", (gx, 5.2, 0.1), (1.2, 1.2, 0.2))
    globe = kit.empty((gx, 5.2, 2.75))
    add("ball", "#3d6b73", (0, 0, 0), (1.8, 1.8, 1.8), parent=globe, rough=0.5)
    for a, z, s in ((0.3, 0.25, 0.9), (2.2, -0.15, 1.0), (4.1, 0.3, 0.8), (5.3, -0.35, 0.6)):
        add("ball", "#c69c5d", (0.62 * math.cos(a), 0.62 * math.sin(a), z), (s * 0.85, s * 0.85, s), parent=globe, rough=0.7)
    add("ring", "#fbbf24", (gx, 5.2, 2.75), (2.1, 2.1, 1.6), (math.pi / 2, 0.4, 0), rough=0.3)

    # the table hides the archivist's legs and carries the picture
    long = 7.4 if not wide else 17
    add("box", "#7a4522", (0, 0.35, 1.18), (long, 2.9, 0.26), rough=0.45)
    add("box", "#4f2b15", (0, 0.5, 0.55), (long - 0.5, 2.2, 1.1), rough=0.7)
    for i in range(-3, 4):
        add("box", "#6b3b1d", (i * (long - 1.2) / 7, -0.62, 0.55), ((long - 1.2) / 7 - 0.12, 0.12, 0.8), rough=0.6)
        add("ball", "#fbbf24", (i * (long - 1.2) / 7, -0.72, 0.6), (0.13, 0.13, 0.13), rough=0.3)
    add("cube", "#e5cd9a", (pic.x, pic.y, 1.33), (3.7, 2.5, 0.03), (0, 0, 0.05), rough=1)  # chart under the picture
    for s in (-1, 1):
        add("cylinder", "#d3b57c", (pic.x + 1.85 * s, pic.y, 1.42), (0.2, 0.2, 2.5), (math.pi / 2, 0, 0.05), rough=0.9)
    flames = []
    spots = [(-2.35, -0.70, 1.31, 0.8), (at.x + 0.85, -0.80, 1.31, 0.3)] if not wide else [(-5.4, -0.3, 1.31, 0.9), (-2.0, -0.7, 1.31, 0.5), (5.4, -0.3, 1.31, 0.9)]
    for x, y, z, h in spots:
        add("cylinder", "#b8860b", (x, y, z + 0.04), (0.55, 0.55, 0.08), rough=0.35)
        add("cylinder", "#f6e7c1", (x, y, z + 0.08 + h / 2), (0.24, 0.24, h), rough=0.6, glow=0.12)
        flames.append(add("ball", "#ffb648", (x, y, z + h + 0.23), (0.13, 0.13, 0.30), glow=5.0))
    for i in range(12):
        def drift(obj, t, at, size, i=i):
            obj.location = at + Vector((0.3 * math.sin(t * 0.5 + i), 0, 0.4 * math.sin(t * 0.4 + i * 1.3)))
        add("faceted", "#ffd79a", (-3.2 + i * 1.37 % 6.4, 1.8 + i * 0.7 % 3, 2.6 + i * 1.13 % 5), (0.04, 0.04, 0.04), glow=1.2, move=drift)

    rig = Rig(kit, at, 1.45, 1.62, 1, turn=0.24)
    skin, coat, dark, felt = "#e6b08a", "#8a5a34", "#5c3820", "#6b4423"
    add("taper", coat, (0, 0, 0.55), (1.42, 0.95, 1.5), parent=rig.body)
    add("taper", dark, (0, 0, -0.35), (1.35, 0.95, 0.6), parent=rig.body)
    cut([(0, 0.25), (0.24, 1.26), (-0.24, 1.26)], "#f1e2c0", (0, -0.40, 0), 0.10, parent=rig.body, rot=(-0.12, 0, 0))
    add("ring", "#b91c1c", (0, 0, 1.22), (0.74, 0.70, 7.0), parent=rig.body, rough=0.9)  # scarf
    add("box", "#b91c1c", (0.24, -0.45, 0.85), (0.24, 0.12, 0.72), (-0.10, 0.1, 0), parent=rig.body, rough=0.9)
    add("box", "#3b2314", (0, -0.40, 0.55), (0.14, 0.12, 1.6), (0, -0.72, 0), parent=rig.body)  # satchel strap
    add("cylinder", skin, (0, 0, 1.32), (0.36, 0.36, 0.3), parent=rig.body)
    add("ball", skin, (0, 0, 0.18), (1.10, 1.04, 1.20), parent=rig.head)
    for s in (-1, 1):
        add("ball", skin, (0.55 * s, 0.03, 0.14), (0.18, 0.22, 0.28), parent=rig.head)
        add("ball", "#efe4d2", (0.50 * s, 0.06, 0.02), (0.22, 0.42, 0.62), parent=rig.head, rough=0.95)  # white sideburns
        add("ball", "#efe4d2", (0.16 * s, -0.53, -0.06), (0.38, 0.18, 0.17), (0, 0.35 * s, 0), parent=rig.head, rough=0.95)  # moustache
        add("ring", "#fbbf24", (0.21 * s, -0.55, 0.22), (0.37, 0.37, 1.5), (math.pi / 2, 0, 0), parent=rig.head, rough=0.3, glow=0.2)
    add("ball", "#c98457", (0, -0.57, 0.10), (0.19, 0.22, 0.20), parent=rig.head)
    add("ball", "#efe4d2", (0, -0.36, -0.40), (0.56, 0.42, 0.42), parent=rig.head, rough=0.95)  # beard
    hat = kit.empty((0, 0.10, 0.66), rig.head, (0.20, 0, 0))  # tipped back: the brim never shades the eyes
    add("cylinder", felt, (0, 0, 0), (1.72, 1.62, 0.07), parent=hat, rough=0.95)
    add("taper", felt, (0, 0, 0.30), (1.06, 1.0, 0.62), parent=hat, rough=0.95)
    add("cylinder", "#2b170c", (0, 0, 0.11), (1.09, 1.03, 0.16), parent=hat, rough=0.8)
    rig.look(-0.49, 0.22, 0.21, (0.13, 0.17), "#1c120b", "#efe4d2", "#5b1f1a", -0.21, 0.20)
    for x in (-0.70, 0.70):
        rig.arm(x, 1.06, 0.62, 0.56, 0.32, coat, skin, hand_size=0.31, cuff=dark)

    key = kit.lamp("AREA", (-3.0, -6.0, 6.5), 520, "#ffd9a8", 3.0, (0, 0.6, 2.8))
    candle = kit.lamp("POINT", (spots[0][0] + 0.2, -1.2, 3.0), 160, "#ff9a3c", 0.35)
    glow_lamp = kit.lamp("POINT", (2.6, 4.6, 7.6), 300, "#ffb060", 0.8)

    def light(time_s, lamp, glow):
        globe.rotation_euler = (0.35, 0, time_s * 0.5)
        flicker = 1 + 0.10 * math.sin(time_s * 9.1) * math.sin(time_s * 3.7)
        for i, flame in enumerate(flames):
            flame.scale = (0.13, 0.13, 0.30 * (1 + 0.22 * math.sin(time_s * 11 + i * 2) * math.sin(time_s * 4.3 + i)))
        key.energy, candle.energy, glow_lamp.energy = 520 * (0.2 + 0.8 * lamp), 160 * flicker * glow ** 0.5, 300 * (0.3 + 0.7 * lamp) * flicker
    return rig, light


def clay(kit, at, pic, wide):
    """CH05: a round clay thinker whose brain shows, and the thought cloud above."""
    add = kit.add
    add("cube", "#79b4e3", (0, 4, -0.25), (60, 30, 0.5), rough=0.9)
    add("cube", "#4d94d3", (0, 11, 9), (60, 0.2, 30), rough=1)
    for x, y, w, h, color in ((-4.6, 8.2, 8, 5.4, "#5ea3dc"), (4.2, 8.8, 9, 7.0, "#569bd6"), (0.8, 7.2, 7, 3.0, "#8cc4ec"), (-11, 8.6, 9, 6, "#569bd6"), (11, 8.2, 9, 5, "#5ea3dc")):
        add("ball", color, (x, y, 0), (w, 2.4, h), rough=0.9)
    # soft shapes that breathe on the hills
    for i, (x, y, s, color) in enumerate(((-3.3, 5.0, 1.5, "#ffb4a2"), (3.4, 4.4, 1.2, "#ffd23f"), (-2.3, 5.8, 0.9, "#fff3d6"), (2.4, 5.6, 0.8, "#ff8a7a"),
                                          *(((-7.5, 5, 1.8, "#ffd23f"), (7.6, 5, 1.7, "#ffb4a2")) if wide else ()))):
        def breathe(obj, t, at, size, i=i):
            k = 1 + 0.07 * math.sin(t * 1.8 + i * 1.7)
            obj.scale = (size.x / k, size.y / k, size.z * k)
        add("ball", color, (x, y, s * 0.42), (s, s, s), rough=0.8, move=breathe)
        add("ball", mix(color, "#ffffff", 0.35), (x + 0.1 * s, y - 0.1, s * 1.02), (s * 0.42,) * 3, rough=0.8)
    span = 24 if wide else 11
    for i, (y, z, s) in enumerate(((7.6, 8.6, 1.0), (8.4, 7.0, 0.8), (6.8, 9.8, 0.75))):
        cloudlet = kit.empty((0, y, z))
        for dx, dz, r in ((-0.8, 0, 1.1), (0, 0.25, 1.5), (0.85, 0, 1.15)):
            add("ball", "#eaf5ff", (dx * s, 0, dz * s), (r * s, 0.7 * s, r * s * 0.85), parent=cloudlet, rough=0.9)

        def drift(obj, t, at, size, i=i):
            obj.location.x = (i * 4.1 + 1 + t * 0.22 * (1 if i % 2 else -1) + span / 2) % span - span / 2
        kit.moves.append((cloudlet, drift, Vector((0, y, z)), Vector((1, 1, 1))))

    # the thought: a cloud behind the picture and the bubbles that lead to it
    cx, cz, grow = pic.x, pic.z, 1.0 if not wide else 1.35
    puffs = ((-1.45, 0.65, 2.0), (-0.45, 1.35, 2.2), (0.85, 1.25, 2.3), (1.65, 0.35, 1.9), (1.25, -0.95, 2.0), (0.0, -1.25, 2.1), (-1.25, -0.75, 2.0), (0.1, 0.1, 3.0))
    for i, (dx, dz, r) in enumerate(puffs):
        def puff(obj, t, at, size, i=i):
            obj.scale = size * (1 + 0.035 * math.sin(t * 1.5 + i))
        add("ball", "#f4faff", (cx + dx * grow, pic.y + 2.1, cz + dz), (r * grow, 0.7, r), rough=0.85, glow=0.05, move=puff)
    start = at + Vector((0.55, 0.3, 3.35))
    end = Vector((cx - 1.0 * grow, pic.y + 1.6, cz - 0.9))
    for i, r in enumerate((0.20, 0.30, 0.42)):
        def rise(obj, t, at, size, i=i):
            obj.location.z = at.z + 0.07 * math.sin(t * 2.2 - i * 0.9)
        add("ball", "#f4faff", start.lerp(end, (i + 0.2) / 3), (r, r, r), rough=0.85, glow=0.05, move=rise)
    add("cylinder", "#ffd23f", (at.x, at.y, 0.12), (2.5, 2.5, 0.28), rough=0.7)
    add("cylinder", "#fff3d6", (at.x, at.y, 0.27), (2.15, 2.15, 0.08), rough=0.8)

    rig = Rig(kit, at + Vector((0, 0, 0.3)), 0.42, 1.30, 1, turn=0.2)
    rig.stretch = 0.035
    body, light_body, pink = "#ff9d7e", "#ffc2a8", "#ff7fa5"
    for x in (-0.36, 0.36):
        add("ball", "#e97d5f", (x, -0.12, 0.13), (0.56, 0.76, 0.32), parent=rig.root)
        add("cylinder", "#e97d5f", (x, 0, 0.35), (0.26, 0.26, 0.4), parent=rig.root)
    add("ball", body, (0, 0, 0.58), (1.62, 1.34, 1.42), parent=rig.body, rough=0.6)
    add("ball", light_body, (0, -0.24, 0.52), (1.10, 0.96, 1.02), parent=rig.body, rough=0.6)
    add("ball", body, (0, 0, 0.18), (1.74, 1.42, 1.36), parent=rig.head, rough=0.6)
    for s in (-1, 1):
        add("ball", pink, (0.56 * s, -0.54, -0.04), (0.28, 0.12, 0.18), parent=rig.head)  # cheeks
    # the brain: two halves of soft folds, open to the air
    brain = kit.empty((0, 0.06, 0.78), rig.head)
    for s in (-1, 1):
        for x, y, z, r in ((0.27, -0.30, 0.02, 0.50), (0.30, 0.12, 0.10, 0.56), (0.24, 0.42, 0.0, 0.48), (0.52, -0.06, -0.10, 0.44), (0.48, 0.30, -0.12, 0.42), (0.19, -0.08, 0.24, 0.44)):
            add("ball", pink, (x * s, y, z), (r, r, r * 0.92), parent=brain, rough=0.45, glow=0.06)
        for x, y, z, r in ((0.13, -0.40, 0.20, 0.30), (0.42, -0.30, 0.20, 0.28), (0.14, 0.16, 0.36, 0.32), (0.45, 0.10, 0.24, 0.30), (0.62, -0.26, 0.02, 0.24)):
            add("ball", "#ff9dbb", (x * s, y, z), (r * 1.25, r, r), (0, 0.5 * s, 0.4 * s), parent=brain, rough=0.45, glow=0.06)
    rig.look(-0.66, 0.20, 0.31, (0.21, 0.27), "#2b2430", "#b8523a", "#8a2f3c", -0.17, 0.34, white="#ffffff", ball=(1.74, 1.42, 1.36, 0.18))
    for x in (-0.76, 0.76):
        rig.arm(x, 0.92, 0.52, 0.48, 0.26, body, light_body, hand_size=0.36, rough=0.6)

    def extra(t, time_s, wave, now):
        busy = 0.10 if now["gesture"] == "think" or now["emotion"] == "thinking" else 0.035
        brain.scale = (1 + busy * math.sin(time_s * 5), 1 + busy * math.sin(time_s * 5 + 0.7), 1 + busy * math.sin(time_s * 5 + 1.4))
    rig.extra = extra

    key = kit.lamp("AREA", (-4.0, -7.0, 8.5), 900, "#fff4df", 6.0, (0, 1, 2.8))
    fill = kit.lamp("AREA", (5.5, -4.0, 5.0), 260, "#ffd9e4", 5.0, (0, 1, 3))
    back = kit.lamp("AREA", (0, 4.6, 11.0), 420, "#e4f2ff", 6.0, (0, 9, 4))

    def light(time_s, lamp, glow):
        key.energy, fill.energy, back.energy = 900 * (0.25 + 0.75 * lamp), 260 * (0.4 + 0.6 * lamp), 420 * (0.25 + 0.75 * lamp)
    return rig, light


# ---------------------------------------------------------------- shots, and how each world moves its camera

# focus, visible height, where the focus sits in the frame (across, up), yaw and pitch in degrees. "face", "chest" and "stage" are places
# of the world; "picture" sizes itself to what was designed.
SHOTS = {
    "wide": ("stage", 1.0, (0.5, 0.21), 0, 6),
    "medium": ("chest", 4.9, (0.36, 0.50), 6, 3),
    "closeup": ("face", 3.7, (0.5, 0.52), 8, 1),
    "low": ("chest", 5.0, (0.42, 0.50), -8, -13),
    "side": ("chest", 5.6, (0.40, 0.50), -24, 5),
    "prop_focus": ("picture", 1.0, (0.5, 0.54), -4, 3),
    "insert": ("picture", 0.88, (0.5, 0.54), 13, 11),
}


def drift(look, u, into, time_s):
    """The camera language: (slide x, slide z, yaw, pitch, zoom, roll) added to the shot at u (0..1 of it), `into` seconds after the cut."""
    c = u - 0.5
    if look == "3d":       # a robot arm: a smooth arc that closes in
        return 0, 0, 11 * c, 0, 1 - 0.07 * u, 0
    if look == "flat":     # a rostrum over layered card: it only slides
        return 0.8 * c, 0, 0, 0, 1 - 0.02 * u, 0
    if look == "marker":   # weightless: rises, turns and rolls a little
        return 0, 0.25 * c, 7 * c, -4 * c, 1 + 0.03 * math.sin(time_s * 0.9), 1.6 * math.sin(time_s * 0.7)
    if look == "blocks":   # a documentary: one slow push in, breathing like a held camera
        return 0.03 * math.sin(time_s * 1.9), 0.02 * math.sin(time_s * 2.7), 2 * c, 0, 1.03 - 0.12 * u, 0
    return 0, 0, 5 * c, 0, 1 + 0.10 * math.exp(-5 * into) * math.cos(8 * into) - 0.03 * u, 0  # clay: lands with a soft bounce


# look: world, lens, presenter, picture centre, room for the picture, lens height of the wide shot; then the same for 16:9.
# finish(color): colour, glow and roughness of the topic's objects; meshes: other primitives for the same shapes.
PORTRAIT, WIDE = 0, 1
CASTS = {
    "3d": {"world": lab, "lens": 38, "face": 2.80, "rest": 0.85, "place": (((-1.45, 0, 0), (0.98, 0.9, 2.6), (3.0, 2.6, 3.7), 9.1), ((-3.6, 0, 0), (1.8, 0.9, 2.6), (6.2, 2.8, 3.4), 7.4)),
           "finish": lambda c: (c, 0.06, 0.35), "meshes": {}, "world_color": "#0b1636"},
    "flat": {"world": paper, "lens": 62, "face": 3.14, "rest": 0.76, "place": (((1.4, 0, 0), (-0.98, 0.9, 2.6), (3.0, 2.6, 3.7), 9.1), ((3.7, 0, 0), (-1.8, 0.9, 2.6), (6.2, 2.8, 3.4), 7.4)),
             "finish": lambda c: (c, 0.0, 1.0), "meshes": {"cylinder": "cyl12", "cone": "cone8", "ball": "faceted2"}, "world_color": "#cfe8c9"},
    "marker": {"world": deck, "lens": 30, "face": 3.30, "rest": None, "place": (((-1.65, 0, 0), (0.95, 1.0, 3.3), (3.0, 2.6, 3.7), 9.1), ((-3.7, 0, 0), (1.8, 1.0, 3.0), (6.0, 3.0, 3.4), 7.4)),
               "finish": lambda c: (mix(c, "#ffffff", 0.12), 0.35, 0.4), "meshes": {}, "world_color": "#1a0f3d"},
    "blocks": {"world": maproom, "lens": 48, "face": 3.28, "rest": 1.36, "place": (((-1.6, 1.0, 0), (0.92, 0.3, 3.1), (3.0, 2.3, 3.5), 8.9), ((-3.6, 1.0, 0), (1.7, 0.3, 3.0), (6.2, 2.3, 3.2), 7.2)),
               "finish": lambda c: (mix(c, "#b0762f", 0.18), 0.05, 0.55), "meshes": {}, "world_color": "#3a2112"},
    "clay": {"world": clay, "lens": 50, "face": 2.20, "rest": None, "place": (((-1.25, 0, 0), (0.85, 1.2, 4.4), (3.1, 2.2, 3.0), 9.5), ((-4.0, 0, 0), (1.9, 1.2, 3.7), (5.6, 2.2, 3.4), 7.8)),
             "finish": lambda c: (mix(c, "#ffffff", 0.10), 0.03, 0.6), "meshes": {}, "world_color": "#a9d1f2"},
}


class Cast:
    """One channel's presenter and world. Same calls for every look."""

    def __init__(self, look, group, mesh_for, material, wide):
        self.look, self.spec, self.kit = look, CASTS[look], Kit(group, mesh_for, material)
        at, pic, self.room, self.view = self.spec["place"][WIDE if wide else PORTRAIT]
        self.at, self.pic, self.aspect = Vector(at), Vector(pic), 16 / 9 if wide else 9 / 16
        self.rig, self.light = self.spec["world"](self.kit, self.at, self.pic, wide)
        self.presenter = bpy.data.collections.new("presenter")
        group.children.link(self.presenter)
        for obj in self.rig.root.children_recursive:
            group.objects.unlink(obj)
            self.presenter.objects.link(obj)

    def place(self, objects):
        """Where the topic's picture goes: (scale, location for its handle, its centre, its [width, depth, height])."""
        scale, (x, y, bottom), size = poses.fit(objects, self.room)
        rest = self.pic.z - size[2] / 2 if self.spec["rest"] is None else self.spec["rest"]
        return scale, Vector((self.pic.x - x * scale, self.pic.y - y * scale, rest - bottom * scale)), Vector((self.pic.x, self.pic.y, rest + size[2] / 2)), size

    def frame(self, cam, t, time_s, scene, before, spans, picture):
        """Poses everything for one frame. t: seconds into the scene; picture: (centre, size) from place()."""
        beats = scene["beats"]
        k, into = poses.beat_at(beats, t)
        shot = beats[k]["shot"]
        until = beats[k + 1]["t"] if k + 1 < len(beats) else scene["end"] - scene["start"]
        p = poses.ease(t / 0.8)
        lamp, glow = (a + (b - a) * p for a, b in zip(MOODS[before.get("mood", "warm")], MOODS[scene.get("mood", "warm")]))
        for obj, move, at, size in self.kit.moves:
            move(obj, time_s, at, size)
        self.light(time_s, lamp, glow)
        self.rig.act(t, time_s, beats, is_talking(time_s, spans))
        self.aim(cam, shot, min(into / max(until - beats[k]["t"], 0.1), 1), into, time_s, picture)

    def aim(self, cam, shot, u, into, time_s, picture):
        name, height, (across, up), yaw, pitch = SHOTS[shot]
        self.presenter.hide_render = name == "picture"  # half a presenter at the edge looks like a mistake
        side = self.rig.side
        if side < 0:
            across, yaw = 1 - across, -yaw
        if name == "picture":
            focus, (w, _, h) = picture[0].copy(), picture[1]
            height *= max(w * 1.2 / self.aspect, h * 1.75, 3.4)
        elif name == "stage":
            focus, height = Vector((0, 0, 0)), self.view
        else:
            focus = self.rig.home + Vector((0, -0.3, self.spec["face"] - self.at.z - (0.55 if name == "chest" else 0)))
        if self.aspect > 1 and name != "stage":
            height *= 1.12
        dx, dz, dyaw, dpitch, zoom, roll = drift(self.look, u, into, time_s)
        height, yaw, pitch = height * zoom, RAD(yaw + dyaw), RAD(pitch + dpitch)
        right = Vector((math.cos(yaw), math.sin(yaw), 0))
        target = focus + right * ((0.5 - across) * height * self.aspect + dx) + Vector((0, 0, (0.5 - up) * height + dz))
        away = Vector((math.sin(yaw) * math.cos(pitch), -math.cos(yaw) * math.cos(pitch), math.sin(pitch)))
        cam.location = target + away * height * self.spec["lens"] / 36
        cam.location.z = max(cam.location.z, 0.25)
        cam.data.lens, cam.data.dof.use_dof = self.spec["lens"], False
        look = (target - cam.location).to_track_quat("-Z", "Y")
        cam.rotation_euler = (look.to_matrix() @ Matrix.Rotation(RAD(roll), 3, "Z")).to_euler()
