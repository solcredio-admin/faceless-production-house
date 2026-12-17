"""Inside Blender: low-poly 3D talking-head duo, cozy room / clean studio sets, and shot/reverse-shot cameras.

Inspired by trending 3D explainer Shorts: two expressive low-poly characters conversing across a stage/table
with animated mouths & gestures synced to real spoken word timings, blinking eyes, emotion poses, warm practical
lighting, floating dust motes, and over-the-shoulder shallow depth-of-field camera cuts.
"""
import math

import bpy
from mathutils import Euler, Vector

TAU = math.tau

# Anchor points for the two speakers and the center educational prop stage.
POS_A = Vector((-2.15, 0.65, 0.0))   # Host (low-poly faceted human, left)
POS_B = Vector((2.15, 0.65, 0.0))    # Partner (expressive companion bot, right)
FACE_A = Vector((-2.15, 0.65, 3.55))
FACE_B = Vector((2.15, 0.65, 3.30))
PROP_CENTER = Vector((0.0, 0.45, 2.65))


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


def build_stage(group, setting, pal, mesh_for, material, mix):
    """Build either a warm cozy low-poly room (@agentmorphy vibe) or a crisp minimalist studio (@ceterasilent vibe).
    Returns a list of (obj, anim_fn) for subtle background motion (floating dust motes) and extra lights."""
    moves = []
    lights = []
    bg, accent, second, text = pal["bg"], pal["accent"], pal["secondary"], pal["text"]

    if setting == "clean_studio":
        floor_col = "#dfe4ec"
        table_col = "#cbd3df"
        pedestal_col = "#b8c2d1"
        _add_part(group, None, "cylinder", mesh_for, material(floor_col, roughness=0.78), (0, 0, -0.2), (70, 70, 0.4))
        # Curved minimalist discussion table / center pedestal
        _add_part(group, None, "cylinder", mesh_for, material(table_col, roughness=0.5), (0, 0.45, 1.32), (2.9, 1.55, 0.14))
        _add_part(group, None, "cylinder", mesh_for, material(pedestal_col, roughness=0.58), (0, 0.45, 0.66), (1.0, 0.85, 1.32))
        # Subtle glowing accent ring embedded around the pedestal
        _add_part(group, None, "ring", mesh_for, material(accent, glow=1.2), (0, 0.45, 1.40), (2.86, 1.52, 0.16))
        # Soft matte studio backdrop wall
        _add_part(group, None, "cube", mesh_for, material("#e6eaf0", roughness=0.92), (0, 12.5, 6.0), (28, 0.4, 16))
        return moves, lights

    # Default: cozy_room (warm evening studio with rugs, lamp, wall frames, books, monitor, dust motes)
    floor_col = mix(bg, "#3a2942", 0.52)
    wall_col = mix(bg, "#262344", 0.58)
    wood_dark = "#5a3a2d"
    wood_warm = "#8c5940"
    _add_part(group, None, "cube", mesh_for, material(floor_col, roughness=0.75), (0, 2.0, -0.2), (32, 24, 0.4))
    # Subtle wood floor plank dividers
    for px in range(-6, 7, 2):
        _add_part(group, None, "cube", mesh_for, material(mix(floor_col, "#120e1e", 0.35), roughness=0.8),
                  (px * 1.4, 2.0, 0.005), (0.06, 20, 0.02))
    # Back & side walls
    _add_part(group, None, "cube", mesh_for, material(wall_col, roughness=0.88), (0, 7.6, 5.5), (26, 0.4, 13))
    _add_part(group, None, "cube", mesh_for, material(mix(wall_col, "#16132b", 0.25), roughness=0.88), (-9.2, 1.0, 5.5), (0.4, 16, 13))
    _add_part(group, None, "cube", mesh_for, material(mix(wall_col, "#16132b", 0.25), roughness=0.88), (9.2, 1.0, 5.5), (0.4, 16, 13))

    # Layered circular rugs on the floor between/under the characters (inspired by @agentmorphy)
    for rx, ry, r_out, col_out in ((-1.1, -1.5, 1.65, "#c5823d"), (0.4, -0.3, 1.55, "#3b7d8a"), (1.3, -1.8, 1.35, "#b34958")):
        _add_part(group, None, "cylinder", mesh_for, material(col_out, roughness=0.9), (rx, ry, 0.02), (r_out, r_out, 0.04))
        _add_part(group, None, "cylinder", mesh_for, material("#efe6d5", roughness=0.9), (rx, ry, 0.03), (r_out * 0.72, r_out * 0.72, 0.04))
        _add_part(group, None, "cylinder", mesh_for, material(col_out, roughness=0.9), (rx, ry, 0.04), (r_out * 0.56, r_out * 0.56, 0.04))

    # Center studio desk/table where the educational 3D props appear
    _add_part(group, None, "cube", mesh_for, material(wood_warm, roughness=0.55), (0, 0.45, 1.30), (2.75, 1.55, 0.16))
    for lx in (-1.20, 1.20):
        for ly in (-0.20, 1.10):
            _add_part(group, None, "cube", mesh_for, material(wood_dark, roughness=0.6), (lx, ly, 0.62), (0.15, 0.15, 1.24))

    # Warm floor lamp behind left side (glowing shade + real warm POINT light!)
    lamp_x, lamp_y = -4.2, 4.2
    _add_part(group, None, "cylinder", mesh_for, material("#3c3340", roughness=0.4), (lamp_x, lamp_y, 0.06), (1.05, 1.05, 0.12))
    _add_part(group, None, "cylinder", mesh_for, material("#c8a96e", roughness=0.35), (lamp_x, lamp_y, 2.8), (0.10, 0.10, 5.5))
    _add_part(group, None, "cone", mesh_for, material("#fde68a", glow=2.4), (lamp_x, lamp_y, 5.55), (1.50, 1.50, 1.12))
    lamp_data = bpy.data.lights.new("cozy_lamp", "POINT")
    lamp_data.energy = 360.0
    lamp_data.color = (1.0, 0.80, 0.50)
    lamp_data.shadow_soft_size = 1.1
    lamp_obj = bpy.data.objects.new("cozy_lamp", lamp_data)
    lamp_obj.location = (lamp_x + 0.5, lamp_y - 0.8, 5.0)
    group.objects.link(lamp_obj)
    lights.append(lamp_obj)

    # Soft front warm bounce light so both faces read warmly without harsh dark shadows
    bounce_data = bpy.data.lights.new("front_bounce", "AREA")
    bounce_data.energy = 240.0
    bounce_data.color = (1.0, 0.90, 0.78)
    bounce_data.size = 5.0
    bounce_obj = bpy.data.objects.new("front_bounce", bounce_data)
    bounce_obj.location = (0.0, -5.8, 5.4)
    bounce_obj.rotation_euler = (math.radians(62), 0, 0)
    group.objects.link(bounce_obj)
    lights.append(bounce_obj)

    # Framed geometric poster + floating bookshelf on back wall
    _add_part(group, None, "cube", mesh_for, material("#2c2544", roughness=0.6), (-1.4, 7.25, 4.9), (2.4, 0.12, 3.0))
    _add_part(group, None, "cube", mesh_for, material("#32476b", roughness=0.7), (-1.4, 7.18, 4.9), (2.1, 0.08, 2.7))
    _add_part(group, None, "cone", mesh_for, material("#e89a54", roughness=0.6), (-1.75, 7.12, 4.35), (1.1, 0.15, 1.45))
    _add_part(group, None, "cone", mesh_for, material("#d97742", roughness=0.6), (-0.95, 7.12, 4.15), (0.95, 0.15, 1.05))
    _add_part(group, None, "ball", mesh_for, material("#fcd34d", glow=0.8), (-0.85, 7.12, 5.55), (0.45, 0.12, 0.45))

    # Wall shelf with colorful low-poly books
    _add_part(group, None, "cube", mesh_for, material(wood_warm, roughness=0.6), (-4.2, 7.1, 3.1), (2.2, 0.55, 0.12))
    book_cols = ("#d9534f", "#f0ad4e", "#5bc0de", "#7c6fa8", "#5cb85c")
    for bi, bcol in enumerate(book_cols):
        bh = 0.72 + (bi % 3) * 0.14
        _add_part(group, None, "cube", mesh_for, material(bcol, roughness=0.65), (-4.9 + bi * 0.32, 7.1, 3.16 + bh / 2), (0.24, 0.42, bh))

    # Back-right glowing monitor / ambient aquarium screen + cool fill light
    _add_part(group, None, "cube", mesh_for, material(wood_dark, roughness=0.55), (4.2, 5.4, 1.15), (3.0, 1.1, 2.3))
    _add_part(group, None, "cube", mesh_for, material("#1e293b", roughness=0.4), (4.2, 5.5, 3.4), (2.7, 0.22, 1.9))
    _add_part(group, None, "cube", mesh_for, material(mix(accent, "#38bdf8", 0.5), glow=1.35), (4.2, 5.36, 3.4), (2.42, 0.08, 1.62))
    screen_data = bpy.data.lights.new("screen_fill", "POINT")
    screen_data.energy = 110.0
    screen_data.color = (0.45, 0.72, 1.0)
    screen_data.shadow_soft_size = 1.0
    screen_obj = bpy.data.objects.new("screen_fill", screen_data)
    screen_obj.location = (3.8, 4.4, 3.4)
    group.objects.link(screen_obj)
    lights.append(screen_obj)

    # Floating warm dust motes drifting softly through the room
    mote_mat = material("#fff1d6", glow=2.0)
    for mi in range(16):
        mx = -4.2 + (mi * 1.37 % 8.4)
        my = 1.2 + (mi * 0.91 % 4.8)
        mz = 1.8 + (mi * 0.73 % 4.5)
        mote = _add_part(group, None, "ball", mesh_for, mote_mat, (mx, my, mz), (0.055, 0.055, 0.055))
        base = Vector((mx, my, mz))

        def drift(obj, t, u, time_s, b=base, idx=mi):
            obj.location = b + Vector((0.22 * math.sin(time_s * 0.6 + idx), 0.12 * math.cos(time_s * 0.45 + idx),
                                       0.28 * math.sin(time_s * 0.8 + idx * 1.3)))
        moves.append((mote, drift))

    return moves, lights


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


def build_duo(group, setting, pal, mesh_for, material, mix, character_preset="default"):
    """Create Speaker A (low-poly faceted human host) and Speaker B (companion bot or unified 'Agy' with Antigravity logo).
    Returns a controller function pose_duo(t, u, time_s, speaker, emotion, speech_spans)."""
    accent, second = pal["accent"], pal["secondary"]
    studio = setting == "clean_studio"
    is_agy = character_preset == "agy_antigravity"

    # ---------- Speaker A: Faceted low-poly human host (left, facing +X right toward center/B) ----------
    skin_col = "#d8dfe9" if studio else "#f2c6a0"
    hair_col = "#94a3b8" if studio else ("#1f2332" if is_agy else "#232533")
    shirt_col = "#c2ccd9" if studio else ("#2f4569" if is_agy else mix(second, "#535fa8", 0.65))
    eye_col = "#161822"
    mouth_col = "#4a2520" if not studio else "#222633"

    # +42 deg around Z turns local -Y (face front) to point right (+X) and slightly toward camera (-Y)
    root_a = _make_empty(group, "char_A", POS_A, (0, 0, math.radians(42)))
    # Seated/standing plinth/chair stool
    if not studio:
        _add_part(group, root_a, "cube", mesh_for, material("#8c583a", roughness=0.6), (0, 0, 0.75), (1.25, 1.05, 1.5))
        _add_part(group, root_a, "cube", mesh_for, material("#6e422b", roughness=0.65), (0, 0.44, 1.75), (1.25, 0.20, 1.35))
    else:
        _add_part(group, root_a, "cube", mesh_for, material("#cfd7e3", roughness=0.55), (-0.26, 0, 0.85), (0.38, 0.40, 1.70))
        _add_part(group, root_a, "cube", mesh_for, material("#cfd7e3", roughness=0.55), (0.26, 0, 0.85), (0.38, 0.40, 1.70))

    body_a = _make_empty(group, "body_A", (0, 0, 1.55), parent=root_a)
    _add_part(group, body_a, "cube", mesh_for, material(shirt_col, roughness=0.6), (0, 0, 0.72), (1.12, 0.64, 1.36))
    _add_part(group, body_a, "cylinder", mesh_for, material(skin_col, roughness=0.55), (0, 0, 1.48), (0.32, 0.32, 0.28))

    head_a = _make_empty(group, "head_A", (0, 0, 1.98), parent=body_a)
    _add_part(group, head_a, "faceted", mesh_for, material(skin_col, roughness=0.52), (0, 0, 0), (1.06, 1.02, 1.12))
    # Nose wedge + sculpted low-poly hair cap & swept spikes hugging the skull
    _add_part(group, head_a, "cone", mesh_for, material(mix(skin_col, "#c78b63", 0.35), roughness=0.55),
              (0, -0.52, -0.02), (0.16, 0.20, 0.22), (math.radians(-85), 0, 0))
    _add_part(group, head_a, "faceted", mesh_for, material(hair_col, roughness=0.72), (0, 0.10, 0.36), (0.98, 0.96, 0.56))
    _add_part(group, head_a, "cube", mesh_for, material(hair_col, roughness=0.72), (0, 0.36, 0.04), (0.86, 0.36, 0.72))
    for hx, hy, hz, rx, ry in ((-0.28, -0.05, 0.56, -0.25, 0.32), (0.02, -0.10, 0.64, -0.30, -0.08), (0.28, -0.02, 0.54, -0.22, -0.35)):
        _add_part(group, head_a, "cone", mesh_for, material(hair_col, roughness=0.72), (hx, hy, hz), (0.34, 0.34, 0.44), (rx, ry, 0))

    eye_al = _add_part(group, head_a, "cube", mesh_for, material(eye_col, roughness=0.2), (-0.20, -0.49, 0.08), (0.12, 0.08, 0.15))
    eye_ar = _add_part(group, head_a, "cube", mesh_for, material(eye_col, roughness=0.2), (0.20, -0.49, 0.08), (0.12, 0.08, 0.15))
    brow_al = _add_part(group, head_a, "cube", mesh_for, material(hair_col, roughness=0.6), (-0.20, -0.50, 0.22), (0.19, 0.07, 0.05))
    brow_ar = _add_part(group, head_a, "cube", mesh_for, material(hair_col, roughness=0.6), (0.20, -0.50, 0.22), (0.19, 0.07, 0.05))
    mouth_a = _add_part(group, head_a, "cube", mesh_for, material(mouth_col, roughness=0.4), (0, -0.50, -0.22), (0.26, 0.08, 0.07))

    # Articulated arms on Speaker A
    arm_al = _make_empty(group, "arm_AL", (-0.66, 0, 1.24), parent=body_a)
    _add_part(group, arm_al, "cube", mesh_for, material(shirt_col, roughness=0.6), (0, -0.16, -0.32), (0.24, 0.24, 0.74), (0.45, 0, 0))
    _add_part(group, arm_al, "faceted", mesh_for, material(skin_col, roughness=0.55), (0, -0.34, -0.64), (0.22, 0.22, 0.22))

    arm_ar = _make_empty(group, "arm_AR", (0.66, 0, 1.24), parent=body_a)
    _add_part(group, arm_ar, "cube", mesh_for, material(shirt_col, roughness=0.6), (0, -0.16, -0.32), (0.24, 0.24, 0.74), (0.45, 0, 0))
    _add_part(group, arm_ar, "faceted", mesh_for, material(skin_col, roughness=0.55), (0, -0.34, -0.64), (0.22, 0.22, 0.22))

    # ---------- Speaker B: Unified 'Agy' (Antigravity logo hovering AI) or default companion bot ----------
    # -42 deg around Z turns local -Y (face front) to point left (-X) and slightly toward camera (-Y)
    root_b = _make_empty(group, "char_B", POS_B, (0, 0, math.radians(-42)))
    stool_col = "#cbd3df" if studio else ("#2b2d42" if is_agy else "#644030")
    _add_part(group, root_b, "cube", mesh_for, material(stool_col, roughness=0.5), (0, 0, 0.92), (1.65, 1.35, 1.84))

    agy_logo_bsdf = None
    eye_bl = eye_br = None
    if is_agy:
        # Glowing antigravity emitter pad on top of the pedestal
        _add_part(group, root_b, "ring", mesh_for, material("#3186FF", glow=2.4), (0, 0, 1.88), (1.28, 1.28, 0.16))
        _add_part(group, root_b, "cylinder", mesh_for, material("#0f172a", roughness=0.35), (0, 0, 1.86), (1.16, 1.16, 0.06))
        # Floating Agy chassis (hovering cleanly above the emitter ring — true antigravity!)
        body_b = _make_empty(group, "body_B", (0, 0, 2.26), parent=root_b)
        _add_part(group, body_b, "cube", mesh_for, material("#1e2438", roughness=0.32), (0, 0, 0.92), (1.56, 1.08, 1.48))
        # Sleek dark visor bezel & recessed face panel framing the glowing 4-color Antigravity Arch logo
        _add_part(group, body_b, "cube", mesh_for, material("#334155", roughness=0.42), (0, -0.53, 0.92), (1.36, 0.08, 1.26))
        _add_part(group, body_b, "cube", mesh_for, material("#090d18", roughness=0.34), (0, -0.56, 0.92), (1.24, 0.06, 1.14))
        _, agy_logo_bsdf = _build_antigravity_arch(group, body_b, loc=(0, -0.61, 1.04), scale=0.92)
        # Animated voice-bar beneath the Antigravity logo
        mouth_b = _add_part(group, body_b, "cube", mesh_for, material("#3186FF", glow=2.2), (0, -0.60, 0.50), (0.48, 0.06, 0.09))
        # Floating Gemini-blue halo ring & orb hovering above Agy's head
        _add_part(group, body_b, "ring", mesh_for, material("#3186FF", glow=1.9), (0, 0, 1.84), (0.82, 0.82, 0.14))
        orb_b = _add_part(group, body_b, "ball", mesh_for, material("#60a5fa", glow=2.2), (0, 0, 1.98), (0.19, 0.19, 0.19))
        # Detached hovering wing-fins (antigravity arms)
        arm_bl = _make_empty(group, "arm_BL", (-0.98, 0, 0.90), parent=body_b)
        _add_part(group, arm_bl, "cube", mesh_for, material("#28314d", roughness=0.35), (-0.08, -0.06, 0), (0.22, 0.24, 0.58))
        _add_part(group, arm_bl, "cube", mesh_for, material("#3186FF", glow=1.6), (-0.08, -0.19, 0), (0.10, 0.04, 0.34))
        arm_br = _make_empty(group, "arm_BR", (0.98, 0, 0.90), parent=body_b)
        _add_part(group, arm_br, "cube", mesh_for, material("#28314d", roughness=0.35), (0.08, -0.06, 0), (0.22, 0.24, 0.58))
        _add_part(group, arm_br, "cube", mesh_for, material("#00B95C", glow=1.6), (0.08, -0.19, 0), (0.10, 0.04, 0.34))
    else:
        bot_col = "#dde3ec" if studio else "#e86335"
        bot_trim = accent
        body_b = _make_empty(group, "body_B", (0, 0, 1.98), parent=root_b)
        # 4 cute stubby voxel legs
        for lx in (-0.38, -0.13, 0.13, 0.38):
            _add_part(group, body_b, "cube", mesh_for, material(mix(bot_col, "#9a3412", 0.25 if not studio else 0.12), roughness=0.48),
                      (lx, 0, 0.14), (0.16, 0.26, 0.30))
        # Main blocky companion torso/head
        _add_part(group, body_b, "cube", mesh_for, material(bot_col, roughness=0.45), (0, 0, 1.02), (1.48, 1.08, 1.42))
        # Top antenna / crown detail
        _add_part(group, body_b, "cylinder", mesh_for, material("#475569", roughness=0.35), (0, 0, 1.86), (0.08, 0.08, 0.28))
        orb_b = _add_part(group, body_b, "ball", mesh_for, material(bot_trim, glow=2.0), (0, 0, 2.05), (0.21, 0.21, 0.21))
        # Expressive face: eyes + glowing accent emblem/mouth
        eye_bl = _add_part(group, body_b, "cube", mesh_for, material(eye_col, roughness=0.2), (-0.32, -0.55, 1.15), (0.15, 0.08, 0.30))
        eye_br = _add_part(group, body_b, "cube", mesh_for, material(eye_col, roughness=0.2), (0.32, -0.55, 1.15), (0.15, 0.08, 0.30))
        mouth_b = _add_part(group, body_b, "cube", mesh_for, material(bot_trim, glow=1.8), (0, -0.55, 0.70), (0.42, 0.08, 0.11))
        if studio:
            for deg in (0, 45, 90, 135):
                _add_part(group, body_b, "cube", mesh_for, material(bot_trim, glow=1.6),
                          (0, -0.56, 1.50), (0.38, 0.04, 0.05), (0, math.radians(deg), 0))
        arm_bl = _make_empty(group, "arm_BL", (-0.82, 0, 0.94), parent=body_b)
        _add_part(group, arm_bl, "cube", mesh_for, material(bot_col, roughness=0.48), (-0.12, -0.10, -0.04), (0.28, 0.26, 0.32))
        arm_br = _make_empty(group, "arm_BR", (0.82, 0, 0.94), parent=body_b)
        _add_part(group, arm_br, "cube", mesh_for, material(bot_col, roughness=0.48), (0.12, -0.10, -0.04), (0.28, 0.26, 0.32))

    def pose_duo(t, u, time_s, speaker, emotion, speech_spans):
        active = is_talking(time_s, speech_spans)
        a_talks = active and speaker in ("A", "both")
        b_talks = active and speaker in ("B", "both")
        # In "both" scenes, alternate emphasis every ~1.6s so they visually converse back and forth
        if speaker == "both":
            turn = int(t / 1.6) % 2
            a_talks = active and turn == 0
            b_talks = active and turn == 1

        hide = speaker == "none"
        for root in (root_a, root_b):
            for obj in [root] + list(root.children_recursive):
                obj.hide_render = hide
        if hide:
            return

        # Emotion modifiers
        speed = {"excited": 1.35, "surprised": 1.4, "skeptical": 0.75, "thinking": 0.65}.get(emotion, 1.0)
        brow_tilt = {"curious": (0.18, -0.08), "skeptical": (-0.22, 0.24), "excited": (0.14, -0.14),
                     "surprised": (0.25, -0.25), "thinking": (-0.15, 0.08)}.get(emotion, (0.0, 0.0))

        # --- Animate Speaker A ---
        talk_wave_a = abs(math.sin(time_s * 14.5 * speed)) if a_talks else 0.0
        mouth_a.scale = (0.26, 0.08, 0.06 + 0.16 * talk_wave_a)
        blink_a = _blink_scale(time_s, 0.0)
        eye_al.scale = (0.12, 0.08, 0.15 * blink_a)
        eye_ar.scale = (0.12, 0.08, 0.15 * blink_a)
        brow_al.rotation_euler = (0, brow_tilt[0], 0)
        brow_ar.rotation_euler = (0, brow_tilt[1], 0)

        if a_talks:
            head_a.rotation_euler = (0.08 * math.sin(time_s * 5.2 * speed), 0.10 * math.sin(time_s * 3.1), 0.10 * math.sin(time_s * 2.4))
            body_a.location = (0, -0.08, 1.55 + 0.04 * math.sin(time_s * 4.0))
            arm_al.rotation_euler = (0.35 + 0.42 * math.sin(time_s * 5.5 * speed), 0, -0.15)
            arm_ar.rotation_euler = (0.45 + 0.48 * math.cos(time_s * 4.8 * speed), 0, 0.25)
        else:
            head_a.rotation_euler = (0.09 * math.sin(time_s * 2.2), 0.04, 0.14)
            body_a.location = (0, 0.0, 1.55 + 0.02 * math.sin(time_s * 1.8))
            arm_al.rotation_euler = (0.05, 0, -0.05)
            arm_ar.rotation_euler = (0.05, 0, 0.05)

        # --- Animate Speaker B (Agy antigravity hover or default bot) ---
        talk_wave_b = abs(math.sin(time_s * 15.0 * speed + 0.7)) if b_talks else 0.0
        if is_agy:
            hover = 0.14 * math.sin(time_s * 2.6)
            mouth_b.scale = (0.42 + 0.24 * talk_wave_b, 0.06, 0.07 + 0.12 * talk_wave_b)
            if agy_logo_bsdf is not None:
                agy_logo_bsdf.inputs["Emission Strength"].default_value = 1.25 + 0.65 * talk_wave_b
            orb_b.scale = (0.19 * (1 + 0.24 * talk_wave_b),) * 3
            if b_talks:
                body_b.location = (0, -0.10, 2.26 + hover + 0.08 * talk_wave_b)
                body_b.rotation_euler = (0.06 * math.sin(time_s * 4.2), 0.08 * math.sin(time_s * 3.0), -0.05 * math.sin(time_s * 2.5))
                arm_bl.rotation_euler = (0.42 + 0.45 * math.sin(time_s * 6.0 * speed), 0, 0.18)
                arm_br.rotation_euler = (0.38 + 0.42 * math.cos(time_s * 5.6 * speed), 0, -0.18)
            else:
                body_b.location = (0, 0.0, 2.26 + hover)
                body_b.rotation_euler = (0.04 * math.sin(time_s * 1.8), -0.07, -0.08)
                arm_bl.rotation_euler = (0.06, 0, 0.05)
                arm_br.rotation_euler = (0.06, 0, -0.05)
        else:
            mouth_b.scale = (0.42 + 0.08 * talk_wave_b, 0.08, 0.08 + 0.18 * talk_wave_b)
            blink_b = _blink_scale(time_s, 1.7)
            eye_bl.scale = (0.15, 0.08, 0.30 * blink_b)
            eye_br.scale = (0.15, 0.08, 0.30 * blink_b)
            orb_b.scale = (0.21 * (1 + 0.22 * talk_wave_b),) * 3
            if b_talks:
                bounce = abs(math.sin(time_s * 7.0 * speed))
                body_b.location = (0, -0.08, 1.98 + 0.14 * bounce)
                body_b.scale = (1.0 + 0.04 * (1 - bounce), 1.0, 0.97 + 0.06 * bounce)
                body_b.rotation_euler = (0.06 * math.sin(time_s * 4.5), 0.08 * math.sin(time_s * 3.3), -0.06 * math.sin(time_s * 2.7))
                arm_bl.rotation_euler = (0.55 + 0.55 * math.sin(time_s * 6.8 * speed), 0, 0.22)
                arm_br.rotation_euler = (0.45 + 0.50 * math.cos(time_s * 6.2 * speed), 0, -0.22)
            else:
                body_b.location = (0, 0.0, 1.98 + 0.03 * math.sin(time_s * 2.1))
                body_b.scale = (1.0, 1.0, 1.0)
                body_b.rotation_euler = (0.05 * math.sin(time_s * 2.0), -0.07, -0.10)
                arm_bl.rotation_euler = (0.08, 0, 0.05)
                arm_br.rotation_euler = (0.08, 0, -0.05)

    return pose_duo


def aim_dialogue(cam, shot, u):
    """Directed shot/reverse-shot framing with shallow Depth of Field on OTS and close-up cuts."""
    drift = (u - 0.5) * 0.48
    cam.data.type = "PERSP"
    cam.data.dof.use_dof = False

    if shot == "ots_a":
        # Over Speaker B's foreground shoulder looking onto Speaker A's face (sharp on A, blurred B edge)
        loc = Vector((2.65 + drift * 0.30, -3.55 + u * 0.35, 3.65 + 0.06 * math.sin(u * math.pi)))
        target = FACE_A + Vector((0.15, 0.0, -0.25))
        cam.data.lens = 48.0
        cam.data.dof.use_dof = True
        cam.data.dof.focus_distance = (target - loc).length
        cam.data.dof.aperture_fstop = 2.4
    elif shot == "ots_b":
        # Over Speaker A's foreground shoulder looking onto Speaker B's face (sharp on B, blurred A edge)
        loc = Vector((-2.65 - drift * 0.30, -3.55 + u * 0.35, 3.62 + 0.06 * math.sin(u * math.pi)))
        target = FACE_B + Vector((-0.15, 0.0, -0.18))
        cam.data.lens = 48.0
        cam.data.dof.use_dof = True
        cam.data.dof.focus_distance = (target - loc).length
        cam.data.dof.aperture_fstop = 2.4
    elif shot == "closeup_a":
        loc = Vector((-0.45 + drift * 0.25, -4.4 + u * 0.45, 3.68))
        target = FACE_A + Vector((0.05, 0.0, -0.20))
        cam.data.lens = 54.0
        cam.data.dof.use_dof = True
        cam.data.dof.focus_distance = (target - loc).length
        cam.data.dof.aperture_fstop = 2.4
    elif shot == "closeup_b":
        loc = Vector((0.35 - drift * 0.25, -4.85 + u * 0.45, 3.55))
        target = FACE_B + Vector((-0.05, 0.0, -0.10))
        cam.data.lens = 46.0
        cam.data.dof.use_dof = True
        cam.data.dof.focus_distance = (target - loc).length
        cam.data.dof.aperture_fstop = 2.4
    elif shot == "prop_focus":
        loc = Vector((drift * 0.75, -8.8 + u * 1.35, 3.85 - u * 0.20))
        target = PROP_CENTER
        cam.data.lens = 44.0
        cam.data.dof.use_dof = True
        cam.data.dof.focus_distance = (target - loc).length
        cam.data.dof.aperture_fstop = 2.8
    else:
        # two_shot: wide establishing frame keeping BOTH characters & center topic prop cleanly inside 9:16
        loc = Vector((drift * 0.65, -13.0 + u * 0.85, 4.75 - u * 0.15))
        target = Vector((0.0, 0.55, 2.55))
        cam.data.lens = 38.0

    cam.location = loc
    cam.rotation_euler = (target - loc).to_track_quat("-Z", "Y").to_euler()
