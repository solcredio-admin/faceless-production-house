"""Runs inside Blender: draws each frame of a motion plan on a transparent background.

blender --background --factory-startup --python blender_render.py -- job.json
job.json: {"plan": {...}, "fonts": {family: path}, "samples": {...}, "frames_dir": "...", "stats": "..."}
"""
import json, math, shutil, sys, time
from pathlib import Path

import bpy

sys.dont_write_bytecode = True  # keep Blender's .pyc files out of the repo
sys.path.insert(0, str(Path(__file__).resolve().parent))
from timeline import state

job = json.loads(Path(sys.argv[sys.argv.index("--") + 1]).read_text())
plan = job["plan"]
W, H, FPS = plan["width"], plan["height"], plan["fps"]
LENS, SENSOR = 50.0, 36.0
DIST = H / 100 * LENS / SENSOR  # 100 px = 1 Blender unit; the z=0 plane fills the frame exactly
MAX_HOOK_PX = 850  # block height, centred on y=760: clear of the top even during a push-in
HOOK_PX, COUNTER_PX, CALLOUT_PX = 230, 440, 180  # matches the on-screen size of the ASS layer's Anton
LAYOUT = plan.get("layout", {})  # a talking head moves the text off the speaker's face
MAX_LINE_PX = LAYOUT.get("max_line_px", 920)
HOOK_PX, COUNTER_PX = LAYOUT.get("hook_px", HOOK_PX), LAYOUT.get("counter_px", COUNTER_PX)
MAX_HOOK_PX = LAYOUT.get("hook_max_px", MAX_HOOK_PX)
HOOK_Y, COUNTER_Y, CALLOUT_Y = LAYOUT.get("hook_y", 760), LAYOUT.get("counter_y", 760), LAYOUT.get("callout_y", 560)

bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene
fonts = {role: bpy.data.fonts.load(job["fonts"][family]) for role, family in plan["fonts"].items()}


def linear(hex_color):
    c = [int(hex_color[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    return [x / 12.92 if x <= 0.04045 else ((x + 0.055) / 1.055) ** 2.4 for x in c] + [1.0]


def material(color):
    """Flat colour with its own opacity: emission mixed with transparency, so no lights are needed."""
    m = bpy.data.materials.new("m")
    if not m.node_tree:
        m.use_nodes = True
    nodes, links = m.node_tree.nodes, m.node_tree.links
    nodes.clear()
    glow, clear = nodes.new("ShaderNodeEmission"), nodes.new("ShaderNodeBsdfTransparent")
    mix, out = nodes.new("ShaderNodeMixShader"), nodes.new("ShaderNodeOutputMaterial")
    glow.inputs["Color"].default_value = linear(color)
    links.new(clear.outputs[0], mix.inputs[1])
    links.new(glow.outputs[0], mix.inputs[2])
    links.new(mix.outputs[0], out.inputs["Surface"])
    m.surface_render_method = "BLENDED"
    return m, mix.inputs[0]


def link(name, data, color, parent=None):
    obj = bpy.data.objects.new(name, data)
    mat, opacity = material(color)
    data.materials.append(mat)
    obj.parent = parent
    scene.collection.objects.link(obj)
    return obj, opacity


def text(body, role, px, color, parent):
    curve = bpy.data.curves.new("t", "FONT")
    curve.body, curve.font, curve.size = body, fonts[role], px / 100
    curve.align_x, curve.align_y = "CENTER", "BOTTOM_BASELINE"
    return link("t", curve, color, parent)


def quad(w, h, color, parent=None):
    mesh = bpy.data.meshes.new("q")
    x, y = w / 200, h / 200
    mesh.from_pydata([(-x, -y, 0), (x, -y, 0), (x, y, 0), (-x, y, 0)], [], [(0, 1, 2, 3)])
    return link("q", mesh, color, parent)


def width_px(obj):
    bpy.context.view_layer.update()
    return obj.dimensions.x * 100


class Label:
    """Text plus a drop shadow (readable over any footage), moved, scaled and faded as one."""

    def __init__(self, body, role, px, color, x, y, boxed=False):
        self.home = ((x - W / 2) / 100, (H / 2 - y) / 100)
        self.root = bpy.data.objects.new("label", None)
        scene.collection.objects.link(self.root)
        self.parts = []  # (object, opacity socket, base opacity)
        if boxed:
            box, op = quad(10, px * 1.25, plan["palette"]["accent"], self.root)
            box.location = (0, px * 0.26 / 100, -0.04)
            self.box = box
            self.parts.append((box, op, 1.0))
        else:
            self.box = None
            shadow, op = text(body, role, px, "#000000", self.root)
            shadow.location = (px * 0.04 / 100, -px * 0.04 / 100, -0.02)
            self.parts.append((shadow, op, 0.6))
        self.face, op = text(body, role, px, color, self.root)
        self.parts.append((self.face, op, 1.0))
        self.fit = 1.0
        self.set_text(body, px)

    def set_text(self, body, px):
        for obj, _, _ in self.parts:
            if obj.type == "FONT":
                obj.data.body = body
        w = width_px(self.face)
        if self.box:
            self.box.scale.x = (w + px * 0.5) / 10
        self.fit = min(1.0, MAX_LINE_PX / max(w, 1))

    def show(self, props):
        for obj, opacity, base in self.parts:
            obj.hide_render = props is None
            if props:
                opacity.default_value = base * props["alpha"]
        if props:
            self.root.location = (self.home[0], self.home[1] - props["dy"] / 100, 0)
            self.root.scale = (self.fit * props["scale"],) * 3


def hook_labels(i, block, px=HOOK_PX):
    """Words keep fixed places, wrapped by measured width, centred on y=760."""
    labels = [Label(w["w"], "display", px, plan["palette"]["text"], W / 2, 0) for w in block["words"]]
    base = [width_px(l.face) for l in labels]
    size = 1.0
    while True:  # shrink a long hook until the block clears the app's top and side controls
        widths = [min(w * size, MAX_LINE_PX) for w in base]
        space, line_h, lines, used = px * size * 0.22, px * size * 1.1, [[]], 0.0
        for j, w in enumerate(widths):
            if lines[-1] and used + space + w > MAX_LINE_PX:
                lines.append([])
                used = 0.0
            used += (space if lines[-1] else 0) + w
            lines[-1].append(j)
        if len(lines) * line_h <= MAX_HOOK_PX or size <= 0.5:
            break
        size -= 0.05
    for j, label in enumerate(labels):
        label.fit = widths[j] / max(base[j], 1)
    for n, line in enumerate(lines):
        x = (W - sum(widths[j] for j in line) - space * (len(line) - 1)) / 2
        y = HOOK_Y + (n - (len(lines) - 1) / 2) * line_h
        for j in line:
            labels[j].home = ((x + widths[j] / 2 - W / 2) / 100, (H / 2 - y) / 100)
            x += widths[j] + space
    return {f"word{i}.{j}": l for j, l in enumerate(labels)}


labels = {}
for i, block in enumerate(plan["text"]):
    labels.update(hook_labels(i, block))
counter_px = {}
for i, c in enumerate(plan["counters"]):
    final = f"{c['prefix']}{c['value']:,.{c['decimals']}f}{c['suffix']}"
    label = Label(final, "display", COUNTER_PX, plan["palette"]["accent"], W / 2, COUNTER_Y)
    labels[f"counter{i}"] = label
    counter_px[f"counter{i}"] = label.fit  # size to the final value so the digits don't pulse while counting
for i, c in enumerate(plan["callouts"]):
    boxed = plan.get("block_highlight", False)
    labels[f"callout{i}"] = Label(c["text"], "display", CALLOUT_PX, plan["palette"]["bg" if boxed else "accent"], W / 2, CALLOUT_Y, boxed)

panel, panel_opacity = quad(W * 1.3, H * 1.3, plan["palette"]["accent"])
line, line_opacity = quad(W, 24, plan["palette"]["accent"])


def apply(st):
    for key, label in labels.items():
        props = st["items"].get(key)
        if props and "text" in props:
            label.set_text(props["text"], COUNTER_PX)
            label.fit = counter_px[key]
        label.show(props)
    tr = st["items"].get("transition")
    panel.hide_render = line.hide_render = True
    if tr:
        kind, p = tr["kind"], tr["p"]
        if kind == "draw-on":
            line.hide_render = False
            line.scale.x, line.location = p, (-W / 200 * (1 - p), 0, 0.1)
            line_opacity.default_value = 1.0
        else:
            panel.hide_render = False
            travel = 1 - 2 * p
            panel.location = (-W * 1.3 / 100 * travel if kind == "wipe" else 0,
                              -H * 1.3 / 100 * travel if kind == "slide" else 0, 0.1)
            panel_opacity.default_value = 0.85 * math.sin(math.pi * p) if kind == "crossfade" else 1.0
    cam_state = st["camera"] or {"x": 0, "zoom": 1, "yaw": 0}
    yaw, dist = math.radians(cam_state["yaw"]), DIST / cam_state["zoom"]
    cam.location = (cam_state["x"] / 100 + dist * math.sin(yaw), 0, dist * math.cos(yaw))
    cam.rotation_euler = (0, yaw, 0)


cam = bpy.data.objects.new("cam", bpy.data.cameras.new("cam"))
cam.data.lens, cam.data.sensor_fit, cam.data.sensor_height = LENS, "VERTICAL", SENSOR
scene.collection.objects.link(cam)
scene.camera = cam

if plan["engine"] == "cycles":
    scene.render.engine = "CYCLES"
    scene.cycles.samples = job["samples"]["cycles"]
    scene.cycles.transparent_max_bounces = 16
else:
    scene.render.engine = "BLENDER_EEVEE"
    scene.eevee.taa_render_samples = job["samples"]["eevee"]
scene.view_settings.view_transform = "Standard"  # palette colours come out exactly
scene.render.film_transparent = True
scene.render.resolution_x, scene.render.resolution_y, scene.render.resolution_percentage = W, H, 100
scene.render.image_settings.file_format = "PNG"
scene.render.image_settings.color_mode = "RGBA"

frames_dir = Path(job["frames_dir"])
previous, previous_file, seconds, reused = None, None, [], 0
for n in range(round(plan["duration_s"] * FPS)):
    out = frames_dir / f"{n + 1:05d}.png"
    st = state(plan, n / FPS)
    if st == previous:
        shutil.copyfile(previous_file, out)
        reused += 1
    else:
        started = time.perf_counter()
        apply(st)
        scene.render.filepath = str(out)
        bpy.ops.render.render(write_still=True)
        seconds.append(time.perf_counter() - started)
    previous, previous_file = st, out
Path(job["stats"]).write_text(json.dumps({"rendered": len(seconds), "reused": reused, "render_seconds": round(sum(seconds), 3)}))
