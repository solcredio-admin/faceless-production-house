"""Blender example: three objects on a floor, camera orbits and pushes in. Writes PNG frames.

blender --background --factory-startup --python scene.py -- style.json out_dir
"""
import json, math, sys

import bpy

style_path, out_dir = sys.argv[sys.argv.index("--") + 1:]
style = json.load(open(style_path))
FRAMES = 90  # 3 s at 30 fps


def linear(hex_color):  # Blender wants linear RGB, the palette is sRGB
    c = [int(hex_color[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    return [x / 12.92 if x <= 0.04045 else ((x + 0.055) / 1.055) ** 2.4 for x in c] + [1.0]


def material(name):
    m = bpy.data.materials.new(name)
    if not m.node_tree:  # 5.x always has one, and use_nodes is deprecated there
        m.use_nodes = True
    m.node_tree.nodes["Principled BSDF"].inputs["Base Color"].default_value = linear(style["palette"][name])
    return m


def add(op, mat, **kw):
    op(**kw)
    bpy.context.object.data.materials.append(material(mat))
    return bpy.context.object


bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene

add(bpy.ops.mesh.primitive_plane_add, "bg", size=60)
add(bpy.ops.mesh.primitive_uv_sphere_add, "accent", radius=1.1, location=(0, 0, 1.1)).data.shade_smooth()
add(bpy.ops.mesh.primitive_cube_add, "secondary", size=1.2, location=(-2.1, 1.0, 0.6))
add(bpy.ops.mesh.primitive_torus_add, "text", major_radius=0.8, minor_radius=0.25, location=(2.0, -0.4, 0.25)).data.shade_smooth()

scene.world = bpy.data.worlds.new("world")
if not scene.world.node_tree:
    scene.world.use_nodes = True
scene.world.node_tree.nodes["Background"].inputs["Color"].default_value = linear(style["palette"]["bg"])
sun = bpy.data.objects.new("sun", bpy.data.lights.new("sun", "SUN"))
sun.data.energy = 3
sun.rotation_euler = (math.radians(45), math.radians(20), 0)
scene.collection.objects.link(sun)

target = bpy.data.objects.new("target", None)
target.location = (0, 0, 1)
scene.collection.objects.link(target)
camera = bpy.data.objects.new("camera", bpy.data.cameras.new("camera"))
camera.data.lens = 34  # wide enough that the 9:16 frame keeps all three objects
scene.collection.objects.link(camera)
scene.camera = camera
look = camera.constraints.new("TRACK_TO")
look.target, look.track_axis, look.up_axis = target, "TRACK_NEGATIVE_Z", "UP_Y"
for f in range(1, FRAMES + 1):
    p = (f - 1) / (FRAMES - 1)
    angle, dist = math.radians(-120 + 55 * p), 14 - 3 * p
    camera.location = (dist * math.cos(angle), dist * math.sin(angle), 5 - 1.5 * p)
    camera.keyframe_insert("location", frame=f)

if style["render_engine"] == "cycles":
    scene.render.engine = "CYCLES"
    scene.cycles.samples = 32
else:
    try:
        scene.render.engine = "BLENDER_EEVEE_NEXT"  # 4.2 to 4.5
    except TypeError:
        scene.render.engine = "BLENDER_EEVEE"
    scene.eevee.taa_render_samples = 16  # default 64: four times the work, little gain on flat materials
scene.render.resolution_x, scene.render.resolution_y = 1080, 1920
scene.frame_start, scene.frame_end, scene.render.fps = 1, FRAMES, 30
scene.render.image_settings.file_format = "PNG"
scene.render.filepath = out_dir + "/"  # frames are 0001.png ...
bpy.ops.render.render(animation=True)
