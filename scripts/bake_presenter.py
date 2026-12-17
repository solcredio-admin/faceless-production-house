"""Bake transparent 3D low-poly sitting chest-up presenter sprites for CH01-CH05 via Blender.

Outputs 360x360 RGBA PNGs under backend/worker/assets/presenter/<CHxx>/{idle,blink,talk_mid,talk_open}.png
so CPU-only stock-footage renders on emeruth composite a crisp, speech-synced 3D low-poly chest-up
talking-head host alongside Vox-style animated callouts, counters, and footage.

Run: blender --background --factory-startup --python scripts/bake_presenter.py
"""
import math
import sys
from pathlib import Path

import bpy
from mathutils import Vector

OUT = Path(__file__).resolve().parents[1] / "backend" / "worker" / "assets" / "presenter"

# Distinct low-poly chest-up presenter look per channel (shirt, trim/collar, hair, skin, desk accent, hair style)
PROFILES = {
    "CH01": {"shirt": "#1e3a5f", "trim": "#38bdf8", "hair": "#1c2030", "skin": "#f0c29c", "desk": "#252b3d", "style": "spiky"},
    "CH02": {"shirt": "#2b3240", "trim": "#f59e0b", "hair": "#2d241f", "skin": "#e8b48a", "desk": "#2b2a2f", "style": "parted"},
    "CH03": {"shirt": "#1c4b47", "trim": "#34d399", "hair": "#232533", "skin": "#f2c6a0", "desk": "#243238", "style": "tousled"},
    "CH04": {"shirt": "#6b2d38", "trim": "#fbbf24", "hair": "#3b2a22", "skin": "#ecc09b", "desk": "#332629", "style": "parted"},
    "CH05": {"shirt": "#3d2c5e", "trim": "#f472b6", "hair": "#1f1b2c", "skin": "#f4c8a6", "desk": "#2c243b", "style": "bob"},
}

STATES = [
    ("idle",      {"mouth": (0.25, 0.08, 0.055), "eye_z": 0.145, "head_rot": (0.00,  0.02, 0.00), "brow_z": 0.00, "talk": False}),
    ("blink",     {"mouth": (0.25, 0.08, 0.055), "eye_z": 0.022, "head_rot": (0.02,  0.02, 0.00), "brow_z": -0.01, "talk": False}),
    ("talk_mid",  {"mouth": (0.27, 0.08, 0.125), "eye_z": 0.145, "head_rot": (-0.03, -0.04, 0.03), "brow_z": 0.02, "talk": True}),
    ("talk_open", {"mouth": (0.29, 0.08, 0.205), "eye_z": 0.150, "head_rot": (-0.05,  0.05, -0.03), "brow_z": 0.035, "talk": True}),
]


def linear(hex_color):
    c = [int(hex_color[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    return [x / 12.92 if x <= 0.04045 else ((x + 0.055) / 1.055) ** 2.4 for x in c] + [1.0]


def mix(a, b, f):
    x, y = (int(a[i:i + 2], 16) for i in (1, 3, 5)), (int(b[i:i + 2], 16) for i in (1, 3, 5))
    return "#" + "".join(f"{round(p + (q - p) * f):02x}" for p, q in zip(x, y))


def make_mat(name, color, roughness=0.5, glow=0.0):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    bsdf = m.node_tree.nodes["Principled BSDF"]
    bsdf.inputs["Base Color"].default_value = linear(color)
    bsdf.inputs["Roughness"].default_value = roughness
    if glow:
        bsdf.inputs["Emission Color"].default_value = linear(color)
        bsdf.inputs["Emission Strength"].default_value = glow
    return m


def mesh_prim(kind):
    ops = {
        "cube": lambda: bpy.ops.mesh.primitive_cube_add(size=1),
        "faceted": lambda: bpy.ops.mesh.primitive_ico_sphere_add(subdivisions=1, radius=0.5),
        "ball": lambda: bpy.ops.mesh.primitive_uv_sphere_add(radius=0.5, segments=32, ring_count=16),
        "cylinder": lambda: bpy.ops.mesh.primitive_cylinder_add(radius=0.5, depth=1, vertices=32),
        "cone": lambda: bpy.ops.mesh.primitive_cone_add(radius1=0.5, depth=1, vertices=24),
    }
    ops[kind]()
    obj = bpy.context.object
    mesh = obj.data
    if kind == "ball":
        for p in mesh.polygons:
            p.use_smooth = True
    mesh.materials.append(None)
    bpy.data.objects.remove(obj)
    return mesh


def add_part(col, parent, kind, meshes, mat, loc=(0, 0, 0), scale=(1, 1, 1), rot=(0, 0, 0)):
    obj = bpy.data.objects.new(kind, meshes[kind])
    col.objects.link(obj)
    obj.material_slots[0].link = "OBJECT"
    obj.material_slots[0].material = mat
    obj.location = loc
    obj.scale = scale
    obj.rotation_euler = rot
    if parent is not None:
        obj.parent = parent
    return obj


def render_channel(ch_id, prof):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    col = scene.collection
    meshes = {k: mesh_prim(k) for k in ("cube", "faceted", "ball", "cylinder", "cone")}

    skin_mat = make_mat("skin", prof["skin"], roughness=0.52)
    nose_mat = make_mat("nose", mix(prof["skin"], "#b87a56", 0.32), roughness=0.55)
    hair_mat = make_mat("hair", prof["hair"], roughness=0.72)
    shirt_mat = make_mat("shirt", prof["shirt"], roughness=0.58)
    trim_mat = make_mat("trim", prof["trim"], roughness=0.35, glow=0.35)
    trim_glow = make_mat("trim_glow", prof["trim"], roughness=0.25, glow=1.7)
    eye_mat = make_mat("eye", "#141620", roughness=0.18)
    mouth_mat = make_mat("mouth", "#421e1b", roughness=0.4)
    desk_mat = make_mat("desk", prof["desk"], roughness=0.45)
    mic_mat = make_mat("mic", "#1f2433", roughness=0.32)

    # Soft dark backdrop disc behind shoulders so presenter pops cleanly over bright or busy stock footage
    # Framed as a clean chest-up sitting bust (slightly angled toward viewer + right side of screen)
    root = bpy.data.objects.new("root", None)
    col.objects.link(root)
    root.rotation_euler = (0, 0, math.radians(16))

    # Chest-up torso & collar (sitting naturally behind the studio desk ledge, zero bottom poke-through)
    add_part(col, root, "cube", meshes, shirt_mat, (0, 0.08, 0.48), (1.28, 0.64, 0.88))
    # Collar/lapel trim V-accent
    add_part(col, root, "cube", meshes, trim_mat, (-0.18, -0.25, 0.72), (0.13, 0.06, 0.34), (0, 0, math.radians(14)))
    add_part(col, root, "cube", meshes, trim_mat, (0.18, -0.25, 0.72), (0.13, 0.06, 0.34), (0, 0, math.radians(-14)))
    # Natural seated low-poly arms resting down toward the desk
    add_part(col, root, "cube", meshes, shirt_mat, (-0.74, 0.02, 0.50), (0.28, 0.34, 0.72), (0.22, 0, 0.14))
    add_part(col, root, "cube", meshes, shirt_mat, (0.74, 0.02, 0.50), (0.28, 0.34, 0.72), (0.22, 0, -0.14))
    # Neck
    add_part(col, root, "cylinder", meshes, skin_mat, (0, 0.02, 1.00), (0.34, 0.34, 0.30))

    # Head pivot
    head = bpy.data.objects.new("head", None)
    col.objects.link(head)
    head.location = (0, 0.0, 1.48)
    head.parent = root

    add_part(col, head, "faceted", meshes, skin_mat, (0, 0, 0), (1.08, 1.04, 1.16))
    # Ears
    add_part(col, head, "faceted", meshes, skin_mat, (-0.52, 0.04, -0.02), (0.18, 0.22, 0.26))
    add_part(col, head, "faceted", meshes, skin_mat, (0.52, 0.04, -0.02), (0.18, 0.22, 0.26))
    # Nose wedge
    add_part(col, head, "cone", meshes, nose_mat, (0, -0.53, -0.03), (0.16, 0.20, 0.22), (math.radians(-85), 0, 0))

    # Hair variations per channel
    add_part(col, head, "faceted", meshes, hair_mat, (0, 0.08, 0.37), (1.02, 1.00, 0.56))
    add_part(col, head, "cube", meshes, hair_mat, (0, 0.38, 0.04), (0.90, 0.34, 0.74))
    if prof["style"] == "spiky":
        for hx, hy, hz, rx, ry in ((-0.28, -0.06, 0.58, -0.25, 0.30), (0.02, -0.10, 0.66, -0.30, -0.06), (0.28, -0.04, 0.56, -0.22, -0.32)):
            add_part(col, head, "cone", meshes, hair_mat, (hx, hy, hz), (0.34, 0.34, 0.44), (rx, ry, 0))
    elif prof["style"] == "parted":
        add_part(col, head, "cube", meshes, hair_mat, (-0.18, -0.14, 0.52), (0.68, 0.54, 0.24), (-0.12, 0.16, 0.08))
        add_part(col, head, "cube", meshes, hair_mat, (0.34, -0.06, 0.46), (0.34, 0.46, 0.22), (-0.08, -0.22, -0.06))
    elif prof["style"] == "bob":
        add_part(col, head, "cube", meshes, hair_mat, (-0.48, 0.12, -0.06), (0.24, 0.52, 0.78), (0, 0.08, 0))
        add_part(col, head, "cube", meshes, hair_mat, (0.48, 0.12, -0.06), (0.24, 0.52, 0.78), (0, -0.08, 0))
        add_part(col, head, "cube", meshes, hair_mat, (0.0, -0.16, 0.48), (0.86, 0.42, 0.22), (-0.18, 0, 0))
    else:  # tousled
        for hx, hy, hz, sc in ((-0.26, -0.08, 0.54, 0.42), (0.06, -0.14, 0.58, 0.46), (0.30, -0.02, 0.50, 0.38)):
            add_part(col, head, "faceted", meshes, hair_mat, (hx, hy, hz), (sc, sc, sc * 0.8))

    eye_l = add_part(col, head, "cube", meshes, eye_mat, (-0.21, -0.50, 0.08), (0.12, 0.06, 0.145))
    eye_r = add_part(col, head, "cube", meshes, eye_mat, (0.21, -0.50, 0.08), (0.12, 0.06, 0.145))
    brow_l = add_part(col, head, "cube", meshes, hair_mat, (-0.21, -0.51, 0.22), (0.19, 0.05, 0.05))
    brow_r = add_part(col, head, "cube", meshes, hair_mat, (0.21, -0.51, 0.22), (0.19, 0.05, 0.05))
    mouth = add_part(col, head, "cube", meshes, mouth_mat, (0, -0.51, -0.22), (0.25, 0.06, 0.055))
    # Disable shadow casting on tiny facial features so EEVEE renders razor-clean low-poly skin facets
    for feat in (eye_l, eye_r, brow_l, brow_r, mouth):
        feat.visible_shadow = False

    # Sleek Vox studio desk ledge right across the lower chest + tiny broadcast podcast mic on the side!
    add_part(col, None, "cube", meshes, desk_mat, (0.0, -0.45, 0.10), (2.25, 0.72, 0.22))
    add_part(col, None, "cube", meshes, trim_glow, (0.0, -0.82, 0.16), (2.25, 0.04, 0.055))
    # Broadcast mic on desk right side (adds unmistakable seated explainer host feel)
    add_part(col, None, "cylinder", meshes, mic_mat, (0.76, -0.55, 0.36), (0.06, 0.06, 0.34), (0, math.radians(-18), 0))
    add_part(col, None, "cylinder", meshes, mic_mat, (0.64, -0.55, 0.58), (0.17, 0.17, 0.30), (0, math.radians(48), 0))
    add_part(col, None, "cylinder", meshes, trim_glow, (0.64, -0.55, 0.58), (0.18, 0.18, 0.03), (0, math.radians(48), 0))

    # Lighting: warm studio key + crisp cool rim + soft fill
    world = bpy.data.worlds.new("w")
    scene.world = world
    world.use_nodes = True
    world.node_tree.nodes["Background"].inputs["Color"].default_value = linear("#1b2236")
    world.node_tree.nodes["Background"].inputs["Strength"].default_value = 0.45

    for name, energy, col_hex, loc, rot, size in (
        ("key", 160.0, "#fff4e6", (-2.2, -3.8, 3.0), (math.radians(62), 0, math.radians(-28)), 3.2),
        ("front", 95.0, "#fff8f0", (0.2, -4.4, 1.8), (math.radians(82), 0, 0), 3.6),
        ("fill", 80.0, "#c8e0ff", (2.8, -3.0, 2.2), (math.radians(66), 0, math.radians(42)), 3.2),
        ("rim", 160.0, prof["trim"], (1.8, 2.6, 3.4), (math.radians(120), 0, math.radians(30)), 2.2),
    ):
        ld = bpy.data.lights.new(name, "AREA")
        ld.energy, ld.color, ld.size = energy, linear(col_hex)[:3], size
        ld.use_shadow = name == "key"
        lo = bpy.data.objects.new(name, ld)
        lo.location, lo.rotation_euler = loc, rot
        col.objects.link(lo)

    cam = bpy.data.objects.new("cam", bpy.data.cameras.new("cam"))
    cam.data.lens = 52.0
    cam.location = Vector((0.0, -4.15, 1.24))
    target = Vector((0.0, 0.0, 1.08))
    cam.rotation_euler = (target - cam.location).to_track_quat("-Z", "Y").to_euler()
    col.objects.link(cam)
    scene.camera = cam

    r = scene.render
    r.engine = "BLENDER_EEVEE"
    scene.eevee.taa_render_samples = 32
    r.film_transparent = True
    scene.view_settings.view_transform = "Standard"
    r.resolution_x, r.resolution_y, r.resolution_percentage = 360, 360, 100
    r.image_settings.file_format = "PNG"
    r.image_settings.color_mode = "RGBA"
    r.image_settings.compression = 90

    ch_dir = OUT / ch_id
    ch_dir.mkdir(parents=True, exist_ok=True)
    for state_name, cfg in STATES:
        mouth.scale = cfg["mouth"]
        eye_l.scale = (0.12, 0.08, cfg["eye_z"])
        eye_r.scale = (0.12, 0.08, cfg["eye_z"])
        brow_l.location = (-0.21, -0.51, 0.22 + cfg["brow_z"])
        brow_r.location = (0.21, -0.51, 0.22 + cfg["brow_z"])
        head.rotation_euler = cfg["head_rot"]
        r.filepath = str(ch_dir / f"{state_name}.png")
        bpy.ops.render.render(write_still=True)


def main():
    for ch_id, prof in PROFILES.items():
        render_channel(ch_id, prof)
    print(f"Baked {len(PROFILES) * len(STATES)} presenter sprites to {OUT}")


if __name__ == "__main__":
    main()
