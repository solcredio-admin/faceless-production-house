"""Inside Blender: the stick-figure look (each designed object drawn as a marker outline, plus a stick presenter)
and the vox look's dot grid."""
import math

import bpy
from mathutils import Euler, Vector

TAU = math.tau


def circle(x, z, r, n=48):
    return [(x + r * math.cos(TAU * i / n), z + r * math.sin(TAU * i / n)) for i in range(n + 1)]


def outline(shape, size, turn):
    """The silhouette of a primitive seen from the front, around its centre: the hull of its points."""
    w, d, h = (v / 2 for v in size)
    rim = [(math.cos(TAU * i / 24), math.sin(TAU * i / 24)) for i in range(24)]
    if shape == "box":
        points = [(x, y, z) for x in (-w, w) for y in (-d, d) for z in (-h, h)]
    elif shape == "cylinder":
        points = [(w * c, d * s, z) for c, s in rim for z in (-h, h)]
    elif shape == "cone":
        points = [(w * c, d * s, -h) for c, s in rim] + [(0, 0, h)]
    elif shape == "ring":
        points = [(w * c, d * s, 0) for c, s in rim]
    else:
        points = [(w * math.cos(TAU * i / 24), 0, h * math.sin(TAU * i / 24)) for i in range(24)]
    spin = Euler([math.radians(a) for a in turn]).to_matrix()
    flat = sorted({(round(v.x, 4), round(v.z, 4)) for v in (spin @ Vector(p) for p in points)})

    def half(run):
        out = []
        for p in run:
            while len(out) > 1 and (out[-1][0] - out[-2][0]) * (p[1] - out[-2][1]) - (out[-1][1] - out[-2][1]) * (p[0] - out[-2][0]) <= 0:
                out.pop()
            out.append(p)
        return out[:-1]
    hull = half(flat) + half(flat[::-1])
    return hull + hull[:1]


def stroke(s, points, colour, start, dur, width=0.09, flat=None):
    """A line that draws itself from `start` for `dur` seconds."""
    curve = bpy.data.curves.new("line", "CURVE")
    curve.dimensions, curve.bevel_depth, curve.bevel_resolution, curve.use_fill_caps = "3D", width, 2, True
    spline = curve.splines.new("POLY")
    spline.points.add(len(points) - 1)
    for p, (x, z) in zip(spline.points, points):
        p.co = (x, 0, z, 1)
    curve.materials.append(flat(colour))
    obj = bpy.data.objects.new("line", curve)
    s.group.objects.link(obj)

    def draw(o, t, u, at, size, turn):
        p = min(max((t - start) / dur, 0), 1)
        o.hide_render = p <= 0
        o.data.bevel_factor_end = p
    s.moves.append((obj, draw, obj.location.copy(), obj.scale.copy(), obj.rotation_euler.copy()))
    return obj


def marker(s, objects, motion, material_of, ink, ground, wide=False):
    step = min(1.6 / len(objects), 0.22)
    for i, o in enumerate(objects):
        points = outline(o["shape"], o["size"], o["turn"])
        if len(points) < 2:
            continue
        line = stroke(s, points, o, 0.05 + i * step, 0.35, 0.07, material_of)
        line.location = o["at"]
        if move := motion(dict(o, turn=[0, 0, 0])):
            s.moves.append((line, move, Vector(o["at"]), Vector((1, 1, 1)), Vector((0, 0, 0))))
    # the presenter: stands bottom left, below the captions, and points up at the drawing
    dx, dz = (-3.6, 6.9) if wide else (0, 0)   # 16:9 shows less height and more width
    parts = [circle(-3.4, -6.7, 0.45), [(-3.4, -7.15), (-3.4, -8.0), (-3.9, -8.65)], [(-3.4, -8.0), (-2.9, -8.65)],
             [(-3.4, -7.45), (-4.1, -7.9)]]
    figure = [stroke(s, [(x + dx, z + dz) for x, z in p], "text", i * 0.08, 0.2, 0.11, lambda _: ink) for i, p in enumerate(parts)]
    figure.append(stroke(s, [(0, 0), (0.85, 0.6)], "text", 0.3, 0.2, 0.11, lambda _: ink))
    arm = figure[-1]
    arm.location = (-3.4 + dx, 0, -7.45 + dz)

    def wave(o, t, u, at, size, turn):
        o.rotation_euler = (0, -0.18 * math.sin(t * 3.2), 0)
    s.moves.append((arm, wave, arm.location.copy(), arm.scale.copy(), arm.rotation_euler.copy()))
    stroke(s, [(-9.4 if wide else -4.9, -8.7 + dz), (9.4 if wide else 4.9, -8.7 + dz)], "secondary", 0.0, 0.5, flat=lambda _: ground)


def dots(add):
    for x in range(-11, 12):   # wide enough for 16:9
        for z in range(-5, 8):
            add((x * 0.95, 16, z * 1.3))
