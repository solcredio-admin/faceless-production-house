"""Blender example for dialogue-3d: two stylized characters across a center prop with shallow DOF push-in.

blender --background --factory-startup --python scene.py -- style.json out_dir
"""
import json, math, sys

import bpy

style_path, out_dir = sys.argv[sys.argv.index("--") + 1:]
style = json.load(open(style_path))
FRAMES = 90  # 3 s at 30 fps


def linear(hex_color):
    c = [int(hex_color[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    return [x / 12.92 if x <= 0.04045 else ((x + 0.055) / 1.055) ** 2.4 for x in c] + [1.0]


def material(color, glow=0.0):
    m = bpy.data.materials.new("m")
    if not m.node_tree:
        m.use_nodes = True
    bsdf = m.node_tree.nodes["Principled BSDF"]
    bsdf.inputs["Base Color"].default_value = linear(color)
    if glow:
        bsdf.inputs["Emission Color"].default_value = linear(color)
        bsdf.inputs["Emission Strength"].default_value = glow
    return m


def add(op, color, glow=0.0, **kw):
    op(**kw)
    bpy.context.object.data.materials.append(material(color, glow))
    return bpy.context.object


bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene
pal = style["palette"]

add(bpy.ops.mesh.primitive_plane_add, pal["bg"], size=60)
# Center table and glowing topic prop
add(bpy.ops.mesh.primitive_cube_add, "#7b4e38", size=1.0, location=(0, 0.4, 0.7), scale=(3.0, 1.4, 1.4))
prop = add(bpy.ops.mesh.primitive_ico_sphere_add, pal["accent"], glow=1.2, subdivisions=1, radius=0.65, location=(0, 0.4, 2.3))
# Left host silhouette and right companion silhouette
add(bpy.ops.mesh.primitive_cube_add, pal["secondary"], size=1.0, location=(-2.3, 0.5, 1.4), scale=(1.1, 0.7, 2.2))
add(bpy.ops.mesh.primitive_ico_sphere_add, "#f2c6a0", subdivisions=1, radius=0.55, location=(-2.3, 0.5, 3.0))
add(bpy.ops.mesh.primitive_cube_add, pal["accent"], size=1.0, location=(2.3, 0.5, 2.4), scale=(1.4, 1.0, 1.4))

scene.world = bpy.data.worlds.new("world")
if not scene.world.node_tree:
    scene.world.use_nodes = True
scene.world.node_tree.nodes["Background"].inputs["Color"].default_value = linear(pal["bg"])

sun = bpy.data.objects.new("sun", bpy.data.lights.new("sun", "SUN"))
sun.data.energy = 2.5
sun.rotation_euler = (math.radians(42), math.radians(18), 0)
scene.collection.objects.link(sun)

target = bpy.data.objects.new("target", None)
target.location = (0, 0.4, 2.2)
scene.collection.objects.link(target)
camera = bpy.data.objects.new("camera", bpy.data.cameras.new("camera"))
camera.data.lens = 40
scene.collection.objects.link(camera)
scene.camera = camera
look = camera.constraints.new("TRACK_TO")
look.target, look.track_axis, look.up_axis = target, "TRACK_NEGATIVE_Z", "UP_Y"

for f in range(1, FRAMES + 1):
    p = (f - 1) / (FRAMES - 1)
    camera.location = (-0.6 + 1.2 * p, -10.5 + 1.4 * p, 4.1 - 0.3 * p)
    camera.keyframe_insert("location", frame=f)
    prop.rotation_euler = (0, 0, p * math.tau)
    prop.keyframe_insert("rotation_euler", frame=f)

try:
    scene.render.engine = "BLENDER_EEVEE_NEXT"
except TypeError:
    scene.render.engine = "BLENDER_EEVEE"
scene.eevee.taa_render_samples = 16
scene.render.resolution_x, scene.render.resolution_y = 1080, 1920
scene.frame_start, scene.frame_end, scene.render.fps = 1, FRAMES, 30
scene.render.image_settings.file_format = "PNG"
scene.render.filepath = out_dir + "/"
bpy.ops.render.render(animation=True)
