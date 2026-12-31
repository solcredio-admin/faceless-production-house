"""Inside Blender: the Ask Agy conversation. A low-poly Host and the hovering Agy talk across a hologram table in a lamp-lit
night room. Everything moves: mouths follow the spoken words, gestures and cameras follow the storyboard's beats, and the
room lives (fish, bubbles, clock, steam, dust) and changes light with the mood. Primitives only."""
import math

import bpy
from mathutils import Vector

import poses

TAU = math.tau
POS_A = Vector((-1.72, 0.65, 0.0))  # Host, left
POS_B = Vector((1.72, 0.65, 0.0))   # Agy, right
FACE_A = POS_A + Vector((0, 0, 3.45))
FACE_B = POS_B + Vector((0, 0, 3.15))
# The topic's picture is designed full size, then shown as a hologram over the table; an "insert" shot fills the frame with it.
HOLO_SCALE, HOLO_AT = 0.42, Vector((0.0, 1.0, 4.05))
MOODS = {"warm": (1.0, 1.0), "tense": (0.55, 1.5), "dread": (0.16, 2.3)}  # lamp, Agy's own light


def is_talking(time_s, spans):
    """True if global video time_s falls inside any spoken word span [[s, e], ...]."""
    if not spans:
        return True
    for s, e in spans:
        if s - 0.04 <= time_s <= e + 0.04:
            return True
    return False


def _add_part(group, parent, kind, mesh_for, mat, loc=(0, 0, 0), scale=(1, 1, 1), rot=(0, 0, 0)):
    obj = bpy.data.objects.new(kind, mesh_for(kind))
    group.objects.link(obj)
    obj.material_slots[0].link = "OBJECT"
    obj.material_slots[0].material = mat
    obj.location = loc
    obj.scale = scale
    obj.rotation_euler = rot
    if parent is not None:
        obj.parent = parent
    return obj


def _make_empty(group, name, loc=(0, 0, 0), rot=(0, 0, 0), parent=None):
    obj = bpy.data.objects.new(name, None)
    group.objects.link(obj)
    obj.location = loc
    obj.rotation_euler = rot
    if parent is not None:
        obj.parent = parent
    return obj


def _blink_scale(time_s, offset=0.0):
    """Natural periodic eye blink every ~3.4 seconds."""
    phase = (time_s + offset) % 3.4
    if 3.18 <= phase <= 3.34:
        return 0.12
    return 1.0


def build_stage(group, mesh_for, material):
    """The room. Returns room(time_s, lamp, glow): fish, clock, steam and dust move, and the light follows the mood."""
    moves = []

    def part(kind, color, at, size, rot=(0, 0, 0), glow=0.0, rough=0.8, move=None):
        obj = _add_part(group, None, kind, mesh_for, material(color, glow=glow, roughness=rough), at, size, rot)
        if move:
            moves.append((obj, move, Vector(at), Vector(size)))
        return obj

    def light(kind, name, at, energy, color, size, rot=(0, 0, 0)):
        data = bpy.data.lights.new(name, kind)
        data.energy, data.color = energy, color
        setattr(data, "size" if kind == "AREA" else "shadow_soft_size", size)
        obj = bpy.data.objects.new(name, data)
        obj.location, obj.rotation_euler = at, rot
        group.objects.link(obj)
        return data

    # Shell: indigo walls, plum plank floor
    part("cube", "#5d4168", (0, 1.0, -0.2), (24, 26, 0.4))
    for px in range(-7, 8):
        part("cube", "#38274a", (px * 1.3, 1.0, 0.005), (0.05, 26, 0.02))
    part("cube", "#3a3a86", (0, 7.6, 6.0), (24, 0.4, 14))
    part("cube", "#2f2f74", (-7.2, 0.0, 6.0), (0.4, 16, 14))
    part("cube", "#2f2f74", (7.2, 0.0, 6.0), (0.4, 16, 14))
    part("cube", "#5a3f63", (0, 7.35, 0.25), (24, 0.12, 0.5))

    for x, y, r, col in ((-1.5, -1.9, 1.7, "#d98a3d"), (0.3, -1.0, 1.6, "#2f8a92"), (1.8, -2.1, 1.5, "#c94a5c")):
        for k, (f, c) in enumerate(((1.0, col), (0.72, "#f3e6d2"), (0.6, col))):
            part("cylinder", c, (x, y, 0.02 + 0.012 * k), (r * f, r * f, 0.04), rough=0.95)

    # Low hologram table: sparks climb from its ring up to the topic's picture
    part("cylinder", "#8a4f35", (0, 0.75, 0.62), (1.25, 1.25, 1.24), rough=0.6)
    part("cylinder", "#b8683f", (0, 0.75, 1.28), (1.75, 1.75, 0.14), rough=0.55)
    part("cylinder", "#101528", (0, 0.75, 1.37), (1.15, 1.15, 0.06), rough=0.3)
    part("ring", "#3186FF", (0, 0.75, 1.41), (1.2, 1.2, 0.9), glow=1.6)
    part("ring", "#3186FF", (0, HOLO_AT.y, HOLO_AT.z - 0.02), (1.5, 1.5, 0.8), glow=1.3)
    for i in range(14):
        a = i * 2.4

        def rise(obj, t, at, size, a=a, i=i):
            p = (t * 0.32 + i / 14) % 1.0
            r = 0.35 + 0.65 * p
            obj.location = (r * math.cos(a + t * 0.8), 0.75 + r * math.sin(a + t * 0.8) * 0.8, 1.45 + 2.5 * p)
            obj.scale = size * (math.sin(math.pi * p) + 0.02)
        part("ball", "#7fc0ff", (0, 0.75, 1.5), (0.07, 0.07, 0.07), glow=1.8, move=rise)

    # Lamp behind the Host
    part("cylinder", "#4a3350", (-3.1, 4.4, 0.06), (1.0, 1.0, 0.12))
    part("cylinder", "#c8963e", (-3.1, 4.4, 2.9), (0.10, 0.10, 5.7), rough=0.4)
    shade = bpy.data.materials.new("shade")
    if not shade.node_tree:
        shade.use_nodes = True
    shade_bsdf = shade.node_tree.nodes["Principled BSDF"]
    shade_bsdf.inputs["Base Color"].default_value = shade_bsdf.inputs["Emission Color"].default_value = _linear("#f2c14e")
    _add_part(group, None, "taper", mesh_for, shade, (-3.1, 4.4, 5.95), (1.7, 1.7, 1.15))
    lamp = light("POINT", "lamp", (-2.7, 3.4, 5.4), 420, (1.0, 0.70, 0.40), 0.9)

    # Poster and books
    part("cube", "#3a3f86", (-3.3, 7.3, 8.6), (2.5, 0.12, 3.0))
    part("cone", "#e88a3a", (-3.7, 7.2, 8.0), (1.4, 0.1, 1.6))
    part("cone", "#c9663a", (-2.8, 7.15, 7.8), (1.1, 0.1, 1.1))
    part("ball", "#f5b942", (-2.7, 7.2, 9.3), (0.5, 0.1, 0.5), glow=0.5)
    part("cube", "#a85f3c", (-4.3, 7.0, 4.3), (2.4, 0.6, 0.14))
    for i, col in enumerate(("#d9534f", "#4a5fc1", "#f0ad4e", "#7c4fa8", "#2f8a92", "#e0703a")):
        h = 0.85 + (i * 7 % 4) * 0.13
        part("cube", col, (-5.2 + i * 0.33, 7.0, 4.37 + h / 2), (0.26, 0.42, h), (0, 0.16 if i == 5 else 0, 0))

    # Wall clock: the seconds hand really turns
    part("cylinder", "#f3e6d2", (3.2, 7.3, 7.6), (1.1, 1.1, 0.12), (math.pi / 2, 0, 0))
    part("ring", "#c8963e", (3.2, 7.22, 7.6), (1.1, 1.1, 1.6), (math.pi / 2, 0, 0))
    for length, wide, rate in ((0.42, 0.05, 1.0), (0.30, 0.08, 0.12)):
        def hand(obj, t, at, size, length=length, rate=rate):
            a = t * rate
            obj.location = (3.2 + math.sin(a) * length / 2, 7.16, 7.6 + math.cos(a) * length / 2)
            obj.rotation_euler = (0, a, 0)
        part("cube", "#2a2140", (3.2, 7.16, 7.6), (wide, 0.04, length), move=hand)

    # Aquarium behind Agy: fish patrol, bubbles rise, weed sways
    part("cube", "#7a4632", (3.9, 6.2, 1.3), (4.0, 1.6, 2.6), rough=0.6)
    part("cube", "#1d2a55", (3.9, 6.5, 4.25), (3.8, 0.9, 3.2), rough=0.4)
    part("cube", "#1f8ca3", (3.9, 6.02, 4.25), (3.5, 0.06, 2.9), glow=0.55)
    part("cube", "#d9b06a", (3.9, 5.9, 2.95), (3.5, 0.2, 0.3))
    for i, (col, z, rate) in enumerate((("#f2a33a", 4.9, 0.55), ("#ef5d6b", 4.0, -0.42), ("#f7d154", 5.25, -0.34), ("#ff8a5c", 3.6, 0.38))):
        for kind, size, back in (("ball", (0.52, 0.10, 0.30), 0.0), ("cone", (0.30, 0.08, 0.26), 0.34)):
            def swim(obj, t, at, size, i=i, z=z, rate=rate, back=back, kind=kind):
                a = t * rate + i * 1.9
                facing = 1 if math.cos(a) * rate > 0 else -1
                obj.location = (3.9 + 1.25 * math.sin(a) - facing * back, 5.9, z + 0.10 * math.sin(t * 1.6 + i))
                if kind == "cone":
                    obj.rotation_euler = (0, facing * (math.pi / 2 + 0.35 * math.sin(t * 9 + i)), 0)
            part(kind, col, (3.9, 5.9, z), size, glow=0.35, move=swim)
    for i in range(6):
        def bubble(obj, t, at, size, i=i):
            p = (t * 0.28 + i / 6) % 1.0
            obj.location = (2.6 + 0.08 * math.sin(t * 4 + i) + 0.5 * (i % 2), 5.88, 3.1 + 2.4 * p)
        part("ball", "#c9f4ff", (2.6, 5.88, 3.1), (0.11, 0.06, 0.11), glow=0.6, move=bubble)
    for i in range(4):
        def weed(obj, t, at, size, i=i):
            obj.rotation_euler = (0, 0.22 * math.sin(t * 1.4 + i), 0)
        part("cone", "#2fae7a", (4.5 + i * 0.24, 5.9, 3.5), (0.22, 0.08, 1.0 + 0.25 * (i % 2)), glow=0.15, move=weed)
    light("POINT", "tank", (3.4, 4.8, 4.4), 130, (0.25, 0.75, 1.0), 1.0)

    # Dust in the lamp light
    for i in range(18):
        def drift(obj, t, at, size, i=i):
            obj.location = at + Vector((0.3 * math.sin(t * 0.6 + i), 0.15 * math.cos(t * 0.45 + i), 0.35 * math.sin(t * 0.7 + i * 1.3)))
        part("ball", "#ffe9c4", (-3.6 + i * 1.37 % 7.2, 1.6 + i * 0.91 % 3.6, 1.8 + i * 1.13 % 6.4), (0.045, 0.045, 0.045), glow=1.4, move=drift)

    front = light("AREA", "front", (-1.5, -6.5, 7.5), 700, (1.0, 0.82, 0.66), 5.0, (math.radians(52), 0, math.radians(-12)))
    aura = light("POINT", "aura", tuple(POS_B + Vector((-0.7, -1.5, 3.0))), 45, (0.25, 0.5, 1.0), 0.6)

    def room(time_s, lamp_level, glow_level):
        for obj, move, at, size in moves:
            move(obj, time_s, at, size)
        flicker = 1 + 0.03 * math.sin(time_s * 9.1) * math.sin(time_s * 3.7)
        lamp.energy, front.energy, aura.energy = 420 * lamp_level * flicker, 700 * (0.25 + 0.75 * lamp_level), 45 * glow_level ** 2
        shade_bsdf.inputs["Emission Strength"].default_value = 1.15 * lamp_level * flicker
    return room


def _linear(hex_color):
    c = [int(hex_color[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    return [x / 12.92 if x <= 0.04045 else ((x + 0.055) / 1.055) ** 2.4 for x in c] + [1.0]


def _antigravity_logo_material(scale=1.0, emission_strength=1.45):
    """Procedural 4-color glowing Google Antigravity / Gemini gradient shader (#3186FF -> #FC413D -> #FFE432 -> #00B95C)."""
    m = bpy.data.materials.new("antigravity_logo")
    if not m.node_tree:
        m.use_nodes = True
    nodes = m.node_tree.nodes
    links = m.node_tree.links
    bsdf = nodes["Principled BSDF"]
    bsdf.inputs["Roughness"].default_value = 0.28

    tex = nodes.new("ShaderNodeTexCoord")
    sep = nodes.new("ShaderNodeSeparateXYZ")
    rng = nodes.new("ShaderNodeMapRange")
    rng.clamp = True
    span = 0.42 * scale
    rng.inputs["From Min"].default_value = -span
    rng.inputs["From Max"].default_value = span
    rng.inputs["To Min"].default_value = 0.0
    rng.inputs["To Max"].default_value = 1.0

    ramp = nodes.new("ShaderNodeValToRGB")
    elems = ramp.color_ramp.elements
    elems[0].position, elems[0].color = 0.14, _linear("#3186FF")  # Google Blue (left foot & leg)
    elems[1].position, elems[1].color = 0.86, _linear("#00B95C")  # Google Green (right leg & foot)
    e_red = ramp.color_ramp.elements.new(0.40)
    e_red.color = _linear("#FC413D")                               # Google Red (left-upper arch)
    e_yel = ramp.color_ramp.elements.new(0.64)
    e_yel.color = _linear("#FFE432")                               # Google Yellow (peak & right-upper arch)

    links.new(tex.outputs["Object"], sep.inputs["Vector"])
    links.new(sep.outputs["X"], rng.inputs["Value"])
    links.new(rng.outputs["Result"], ramp.inputs["Fac"])
    links.new(ramp.outputs["Color"], bsdf.inputs["Base Color"])
    links.new(ramp.outputs["Color"], bsdf.inputs["Emission Color"])
    bsdf.inputs["Emission Strength"].default_value = emission_strength
    return m, bsdf


def _build_antigravity_arch(group, parent, loc=(0, -0.57, 1.15), scale=1.0):
    """3D beveled Google Antigravity open rounded-A arch logo with gently flared feet and 4-color glowing gradient."""
    # Sampled smooth open arch points in local (x, z), centered at (0, 0)
    pts = [
        (-0.46, -0.34), (-0.38, -0.28), (-0.30, -0.10), (-0.22, 0.14),
        (-0.12, 0.32), (0.00, 0.39), (0.12, 0.32), (0.22, 0.14),
        (0.30, -0.10), (0.38, -0.28), (0.46, -0.34),
    ]
    curve = bpy.data.curves.new("antigravity_arch", "CURVE")
    curve.dimensions = "3D"
    curve.bevel_depth = 0.088 * scale
    curve.bevel_resolution = 5
    curve.use_fill_caps = True
    spline = curve.splines.new("NURBS")
    spline.points.add(len(pts) - 1)
    for sp, (x, z) in zip(spline.points, pts):
        sp.co = (x * scale, 0.0, z * scale, 1.0)
    spline.use_endpoint_u = True
    mat, bsdf = _antigravity_logo_material(scale=scale, emission_strength=1.45)
    curve.materials.append(mat)
    obj = bpy.data.objects.new("antigravity_arch", curve)
    group.objects.link(obj)
    obj.location = loc
    obj.parent = parent
    return obj, bsdf


def build_duo(group, mesh_for, material):
    """The Host and Agy, always the same two. Returns act(t, time_s, scene, glow, spans)."""

    def part(parent, kind, color, at, size, rot=(0, 0, 0), glow=0.0, rough=0.7):
        return _add_part(group, parent, kind, mesh_for, material(color, glow=glow, roughness=rough), at, size, rot)

    # ---------- Host: low-poly, spiky dark hair, violet hoodie, orange armchair. Faces -Y, turned toward Agy ----------
    skin, hair, hoodie, hoodie_dark, ink = "#eeb086", "#2b2338", "#6a6fc9", "#5257a8", "#17131f"
    root_a = _make_empty(group, "host", POS_A, (0, 0, math.radians(30)))
    for at, size in (((0, 0.05, 0.72), (1.55, 1.3, 0.75)), ((0, 0.68, 1.45), (1.6, 0.36, 2.2)),
                     ((-0.80, 0.02, 1.05), (0.30, 1.25, 1.05)), ((0.80, 0.02, 1.05), (0.30, 1.25, 1.05))):
        part(root_a, "cube", "#d0763a", at, size)
    part(root_a, "cube", "#8a4f35", (0, 0.1, 0.18), (1.7, 1.3, 0.36))
    for x in (-0.28, 0.28):  # legs over the seat edge
        part(root_a, "cube", "#3b4a8c", (x, -0.42, 1.20), (0.40, 0.95, 0.36))
        part(root_a, "cube", "#3b4a8c", (x, -0.86, 0.68), (0.34, 0.34, 0.95))
        part(root_a, "cube", "#f1e7dc", (x, -0.98, 0.14), (0.38, 0.62, 0.26))
    body_a = _make_empty(group, "host_body", (0, 0, 1.30), parent=root_a)
    part(body_a, "taper", hoodie, (0, 0, 0.68), (1.28, 0.92, 1.42))
    part(body_a, "taper", hoodie_dark, (0, 0.02, 1.40), (0.78, 0.70, 0.24))  # hood
    part(body_a, "cube", hoodie_dark, (0, -0.40, 0.36), (0.56, 0.12, 0.34))   # pocket
    for x in (-0.12, 0.12):
        part(body_a, "cylinder", "#f1e7dc", (x, -0.40, 1.05), (0.035, 0.035, 0.36), (0.10, 0, 0))
    part(body_a, "cylinder", skin, (0, 0, 1.50), (0.30, 0.30, 0.26))
    head_a = _make_empty(group, "host_head", (0, -0.02, 2.10), parent=body_a)
    part(head_a, "faceted2", skin, (0, 0, 0), (1.12, 1.06, 1.22))
    for x in (-0.55, 0.55):
        part(head_a, "faceted", skin, (x, 0.04, -0.04), (0.18, 0.24, 0.28))
    part(head_a, "cone", "#e09a70", (0, -0.56, -0.08), (0.17, 0.18, 0.20), (math.radians(80), 0, 0))
    part(head_a, "faceted2", hair, (0, 0.13, 0.22), (1.22, 1.08, 1.04))
    for x, y, z, rx, ry, k in ((-0.42, -0.22, 0.52, 0.5, -0.7, 1.0), (-0.16, -0.32, 0.64, 0.6, -0.25, 1.15), (0.14, -0.32, 0.66, 0.55, 0.2, 1.2),
                               (0.42, -0.2, 0.52, 0.45, 0.7, 1.0), (0.0, 0.02, 0.80, 0.0, 0.0, 1.2), (-0.34, 0.12, 0.70, -0.1, -0.5, 1.1),
                               (0.34, 0.12, 0.70, -0.1, 0.5, 1.1), (0.0, 0.45, 0.62, -0.8, 0.0, 1.2)):
        part(head_a, "cone4", hair, (x, y, z), (0.40 * k, 0.40 * k, 0.52 * k), (rx, ry, 0))
    eyes = [part(head_a, "ball", ink, (x, -0.495, 0.05), (0.13, 0.08, 0.17), rough=0.9) for x in (-0.21, 0.21)]
    glints = [part(head_a, "ball", "#ffffff", (x + 0.03, -0.535, 0.09), (0.04, 0.03, 0.04), glow=0.8) for x in (-0.21, 0.21)]
    brows = [part(head_a, "cube", hair, (x, -0.51, 0.23), (0.22, 0.07, 0.05)) for x in (-0.21, 0.21)]
    mouth_a = part(head_a, "ball", "#6b2430", (0, -0.475, -0.27), (0.22, 0.08, 0.05), rough=0.9)

    def arm(x):
        shoulder = _make_empty(group, "arm", (x, -0.02, 1.18), parent=body_a)
        shoulder.rotation_mode = "YXZ"  # out first, then swing: a raised arm still opens away from the face
        part(shoulder, "taper", hoodie, (0, 0, -0.28), (0.36, 0.36, 0.66), (math.pi, 0, 0))
        elbow = _make_empty(group, "elbow", (0, 0, -0.58), parent=shoulder)
        part(elbow, "faceted", hoodie, (0, 0, 0), (0.33, 0.33, 0.33))
        part(elbow, "taper", hoodie, (0, 0, -0.26), (0.32, 0.32, 0.56), (math.pi, 0, 0))
        part(elbow, "faceted", skin, (0, 0, -0.62), (0.29, 0.29, 0.33))
        return shoulder, elbow
    arm_l, arm_r = arm(-0.60), arm(0.60)
    finger = part(arm_r[1], "cube", skin, (0, -0.03, -0.80), (0.09, 0.09, 0.22))

    # ---------- Agy: hovering dark screen with the glowing four-colour arch ----------
    root_b = _make_empty(group, "agy", POS_B, (0, 0, math.radians(-30)))
    part(root_b, "cube", "#2b2d52", (0, 0, 0.80), (1.55, 1.3, 1.60), rough=0.5)
    part(root_b, "ring", "#3186FF", (0, 0, 1.63), (1.22, 1.22, 1.6), glow=1.6)
    part(root_b, "cylinder", "#0f172a", (0, 0, 1.61), (1.1, 1.1, 0.06), rough=0.35)
    body_b = _make_empty(group, "agy_body", (0, 0, 3.10), parent=root_b)
    part(body_b, "cube", "#262d4d", (0, 0, 0), (1.62, 1.08, 1.54), rough=0.4)
    part(body_b, "cube", "#3d4a6b", (0, -0.53, 0), (1.42, 0.08, 1.32), rough=0.5)
    part(body_b, "cube", "#090d18", (0, -0.56, 0), (1.29, 0.06, 1.19), rough=0.6)
    _, logo = _build_antigravity_arch(group, body_b, loc=(0, -0.63, 0.13), scale=0.95)
    voice = [part(body_b, "cube", "#3186FF", (-0.24 + 0.12 * i, -0.61, -0.42), (0.08, 0.05, 0.08), glow=1.4) for i in range(5)]
    halo = part(body_b, "ring", "#3186FF", (0, 0, 0.98), (0.86, 0.86, 1.2), glow=1.5)
    orb = part(body_b, "ball", "#7fc0ff", (0, 0, 1.14), (0.20, 0.20, 0.20), glow=1.6)

    def fin(x, color):
        hinge = _make_empty(group, "fin", (x, 0, 0.18), parent=body_b)
        hinge.rotation_mode = "YXZ"
        part(hinge, "cube", "#303a61", (0, -0.04, -0.20), (0.22, 0.28, 0.66), rough=0.4)
        part(hinge, "cube", color, (0, -0.19, -0.20), (0.11, 0.04, 0.42), glow=1.3)
        return hinge
    fin_l, fin_r = fin(-1.02, "#3186FF"), fin(1.02, "#00B95C")

    brow_tilt = {"curious": (0.05, 0.20, 0.05), "skeptical": (-0.02, 0.05, -0.30), "excited": (0.07, -0.12, 0.12), "surprised": (0.11, -0.20, 0.20),
                 "thinking": (0.02, 0.22, 0.0), "worried": (0.05, -0.35, 0.35), "ominous": (-0.04, 0.28, -0.28)}  # rise, left, right
    squash = {"surprised": 1.3, "excited": 1.12, "skeptical": 0.62, "thinking": 0.8, "ominous": 0.7}

    def act(t, time_s, scene, glow, spans):
        beats = scene["beats"]
        now = beats[poses.beat_at(beats, t)[0]]
        talking, speaker = is_talking(time_s, spans), scene["speaker"]
        a_talks, b_talks = talking and speaker == "A", talking and speaker == "B"
        mine, theirs = ("gesture", "reaction") if speaker == "A" else ("reaction", "gesture")

        lean, sway, rise, nod, tilt, turn, *arms = poses.acting(poses.host, beats, mine, t)
        body_a.location, body_a.rotation_euler = (0, 0, 1.30 + rise), (lean, sway, 0)
        head_a.rotation_euler = (nod, tilt, turn + 0.18)
        for (shoulder, elbow), side, (swing, out, bend) in ((arm_l, 1, arms[:3]), (arm_r, -1, arms[3:])):
            shoulder.rotation_euler, elbow.rotation_euler = (swing, side * out, 0), (bend, 0, 0)
        finger.hide_render = not now[mine].startswith("point")  # a raised fist with a finger out means something else
        # two rates that never line up read as syllables, one alone reads as a machine
        wave = abs(math.sin(time_s * 13.0) * 0.7 + math.sin(time_s * 7.3) * 0.3) if a_talks else 0.0
        smile = 0.24 if now["emotion"] in ("excited", "curious", "explaining") else 0.17
        mouth_a.scale = (smile - 0.04 * wave, 0.08, 0.045 + 0.19 * wave)
        lid = _blink_scale(time_s) * squash.get(now["emotion"], 1.0)
        for eye, glint in zip(eyes, glints):
            eye.scale, glint.scale = (0.13, 0.08, 0.17 * lid), (0.04, 0.03, 0.04 * min(lid, 1))
        up, left, right = brow_tilt.get(now["emotion"], (0.0, 0.0, 0.0))
        for brow, x, r in zip(brows, (-0.21, 0.21), (left, right)):
            brow.location, brow.rotation_euler = (x, -0.51, 0.23 + up), (0, r, 0)

        x, y, z, pitch, roll, yaw, grow, l_swing, l_out, r_swing, r_out = poses.acting(poses.agy, beats, theirs, t)
        body_b.location, body_b.scale = (x, y, 3.10 + z), (grow, grow, grow)
        body_b.rotation_euler = (pitch, roll, yaw + poses.spin_turn(beats, theirs, t))
        fin_l.rotation_euler, fin_r.rotation_euler = (l_swing, l_out, 0), (r_swing, -r_out, 0)
        fin_l.location, fin_r.location = (-1.02 - 0.18 * l_out, 0, 0.18), (1.02 + 0.18 * r_out, 0, 0.18)
        loud = abs(math.sin(time_s * 14.0) * 0.6 + math.sin(time_s * 8.1) * 0.4) if b_talks else 0.0
        for i, bar in enumerate(voice):
            level = abs(math.sin(time_s * (9 + 2.3 * i) + i)) if b_talks else 0.05 * (1 + math.sin(time_s * 2 + i))
            bar.scale = (0.08, 0.05, 0.06 + 0.24 * level)
        logo.inputs["Emission Strength"].default_value = 0.55 + 0.12 * glow + 0.30 * loud
        halo.rotation_euler = (0.22 * math.sin(time_s * 1.9), 0.22 * math.cos(time_s * 1.9), 0)
        orb.location = (0, 0, 1.14 + 0.06 * math.sin(time_s * 3.1))
        orb.scale = (0.20 * (1 + 0.35 * loud),) * 3

    return act


# shot: camera place, target, how it moves over the shot, lens (36 mm tall sensor), f-stop or None for everything sharp
SHOTS = {
    "two_shot": ((-0.5, -11.0, 4.6), (0.0, 0.7, 3.55), (0.9, 0.9, -0.1), 38, None),
    "ots_a": ((3.15, -2.9, 4.1), FACE_A + Vector((0.35, 0, -0.10)), (-0.25, 0.35, 0.0), 40, 2.8),
    "ots_b": ((-3.15, -2.9, 4.25), FACE_B + Vector((-0.35, 0, 0.0)), (0.25, 0.35, 0.0), 40, 2.8),
    "closeup_a": ((-0.55, -3.7, 3.70), FACE_A + Vector((0.0, 0, -0.25)), (-0.15, 0.6, 0.0), 40, 2.4),
    "closeup_b": ((0.55, -4.1, 3.35), FACE_B + Vector((0.0, 0, 0.0)), (0.15, 0.6, 0.0), 38, 2.4),
    "low_b": ((-0.2, -4.0, 2.15), FACE_B + Vector((0.0, 0, 0.05)), (0.25, 0.5, -0.1), 34, 3.2),
    "insert": ((0.0, -4.5, 5.0), (0.0, 1.8, 5.35), None, 40, 2.0),
    "prop_focus": ((0.5, -8.2, 3.7), (0.0, 0.9, 4.45), (-0.9, 0.8, 0.2), 42, 4.0),
}


INSERT_DRIFT = {"push-in": (0.2, 1.1, 0), "pull-out": (-0.2, -1.1, 0), "pan-left": (-1.3, 0.2, 0), "pan-right": (1.3, 0.2, 0), "orbit": (2.4, 0.3, 0.3)}


def aim_dialogue(cam, shot, u, move):
    """One directed shot, always drifting. The lens focuses on whoever the shot is about."""
    at, target, drift, lens, fstop = SHOTS[shot]
    drift = drift or INSERT_DRIFT.get(move, (0.5, 0.5, 0))
    loc, target = Vector(at) + Vector(drift) * (u - 0.5), Vector(target)
    cam.data.lens = lens
    cam.data.dof.use_dof = fstop is not None
    if fstop:
        cam.data.dof.focus_distance = (target - loc).length - (0 if shot in ("insert", "prop_focus") else 0.5)  # the face, not the middle of the head
        cam.data.dof.aperture_fstop = fstop
    cam.location = loc
    cam.rotation_euler = (target - loc).to_track_quat("-Z", "Y").to_euler()
