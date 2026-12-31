"""Blender example for soft-clay: a round clay thinker with a pink brain, breathing under a thought cloud.

blender --background --factory-startup --python scene.py -- style.json out_dir
"""
import json, math, sys

import bpy

style_path, out_dir = sys.argv[sys.argv.index("--") + 1:]
pal = json.load(open(style_path))["palette"]
FRAMES = 90  # 3 s at 30 fps


def linear(hex_color):
    c = [int(hex_color[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    return [x / 12.92 if x <= 0.04045 else ((x + 0.055) / 1.055) ** 2.4 for x in c] + [1.0]


def ball(color, at, size):
    bpy.ops.mesh.primitive_uv_sphere_add(radius=0.5, segments=48, ring_count=24, location=at)
    obj = bpy.context.object
    obj.scale = size
    bpy.ops.object.shade_smooth()
    m = bpy.data.materials.new("m")
    if not m.node_tree:
        m.use_nodes = True
    m.node_tree.nodes["Principled BSDF"].inputs["Base Color"].default_value = linear(color)
    obj.data.materials.append(m)
    return obj


bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene
ball(pal["accent"], (-0.9, 0, 0), (2.6, 2.6, 0.4))
body = ball(pal["secondary"], (-0.9, 0, 1.2), (1.8, 1.5, 2.1))
for x in (-0.3, 0.3):
    ball("#ff7fa5", (-0.9 + x, 0, 2.35), (0.75, 0.9, 0.7))
    ball("#ffffff", (-0.9 + x, -0.62, 1.5), (0.42, 0.2, 0.5))
    ball("#2b2430", (-0.9 + x, -0.74, 1.5), (0.2, 0.1, 0.26))
for x, z, r in ((0.2, 2.9, 0.3), (-0.2, 4.6, 1.9), (0.9, 5.0, 2.2), (1.9, 4.5, 1.8), (0.8, 4.2, 2.0)):
    ball("#f4faff", (x, 1.0, z), (r, 0.7, r))
idea = ball(pal["accent"], (0.8, 0.2, 4.6), (1.4, 1.4, 1.4))

scene.world = bpy.data.worlds.new("world")
if not scene.world.node_tree:
    scene.world.use_nodes = True
scene.world.node_tree.nodes["Background"].inputs["Color"].default_value = linear(pal["bg"])
sun = bpy.data.objects.new("sun", bpy.data.lights.new("sun", "SUN"))
sun.data.energy, sun.data.angle = 2.5, 0.5
sun.rotation_euler = (math.radians(42), math.radians(-18), 0)
scene.collection.objects.link(sun)
camera = bpy.data.objects.new("camera", bpy.data.cameras.new("camera"))
camera.data.lens, camera.location, camera.rotation_euler = 50, (0.2, -17, 3.0), (math.pi / 2, 0, 0)
scene.collection.objects.link(camera)
scene.camera = camera

for f in range(1, FRAMES + 1, 3):
    p = (f - 1) / (FRAMES - 1) * math.tau
    body.scale = (1.8 - 0.05 * math.sin(3 * p), 1.5, 2.1 + 0.08 * math.sin(3 * p))
    body.keyframe_insert("scale", frame=f)
    idea.scale = (1.4 + 0.1 * math.sin(2 * p),) * 3
    idea.keyframe_insert("scale", frame=f)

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
