"""Inside Blender: the stick-figure look (marker lines that draw themselves, and a stick figure) and the vox
look's block backdrop. Coordinates are in the x/z plane facing the camera; the frame is 10.8 wide, 19.2 tall."""
import math

import bpy

TAU = math.tau


def circle(x, z, r, n=48, start=0.0, turn=TAU, squash=1.0):
    return [(x + r * math.cos(start + turn * i / n), z + r * squash * math.sin(start + turn * i / n)) for i in range(n + 1)]


def box(x, z, w, h):
    return [(x, z), (x + w, z), (x + w, z + h), (x, z + h), (x, z)]


def drawing(subject, rng):
    """[(polyline, colour role)] for one subject, centred around z=2."""
    L, c = [], "text"
    add = lambda points, colour=c: L.append((points, colour))
    if subject == "globe":
        add(circle(0, 2, 3))
        for s in (0.35, 0.75):
            add([(x * s, z) for x, z in circle(0, 2, 3)], "secondary")
        for h in (-1.5, 0, 1.5):
            w = math.sqrt(9 - h * h)
            add([(-w, 2 + h), (w, 2 + h)], "secondary")
    elif subject == "city":
        x = -4.2
        for h in (3, 5, 4, 6, 2.5):
            add(box(x, -0.5, 1.4, h))
            for k in range(int(h) - 1):
                add([(x + 0.35, 0.2 + k), (x + 1.05, 0.2 + k)], "accent")
            x += 1.7
    elif subject == "coins":
        for x, n in ((-2.5, 4), (0, 7), (2.5, 3)):
            for k in range(n):
                add(circle(x, -0.2 + k * 0.55, 1.0, squash=0.3), "accent" if k == n - 1 else "text")
        add([(-3.5, 4), (-1.5, 5), (0.5, 4.8), (3.5, 6.5)], "accent")
        add([(2.7, 6.4), (3.5, 6.5), (3.2, 5.7)], "accent")
    elif subject == "rocket":
        add([(-1, 0), (-1, 4), (0, 6), (1, 4), (1, 0), (-1, 0)])
        add([(-1, 1.5), (-2.2, -0.4), (-1, 0.3)], "accent")
        add([(1, 1.5), (2.2, -0.4), (1, 0.3)], "accent")
        add(circle(0, 3.2, 0.55), "secondary")
        add([(-0.7, -0.2), (-0.35, -2), (0, -0.7), (0.35, -2.4), (0.7, -0.2)], "accent")
        for _ in range(8):
            x, z = rng.choice((-1, 1)) * rng.uniform(2.5, 4.6), rng.uniform(0, 7)
            add([(x - 0.2, z), (x + 0.2, z)], "secondary")
            add([(x, z - 0.2), (x, z + 0.2)], "secondary")
    elif subject == "clock":
        add(circle(0, 2.5, 3.3))
        for h in range(12):
            a = h * TAU / 12
            add([(2.8 * math.sin(a), 2.5 + 2.8 * math.cos(a)), (3.15 * math.sin(a), 2.5 + 3.15 * math.cos(a))], "secondary")
        add([(0, 2.5), (0, 4.8)], "accent")
        add([(0, 2.5), (1.6, 1.7)], "accent")
    elif subject == "water":
        for k in range(4):
            add([(-5 + i * 0.25, k * 0.9 - 1 + 0.35 * math.sin(i * 0.8 + k)) for i in range(41)], "secondary")
        add([(-2, 2.8), (2, 2.8), (1.3, 1.9), (-1.3, 1.9), (-2, 2.8)])
        add([(0, 2.8), (0, 6), (2.2, 3.4), (0, 3.4)], "accent")
    elif subject == "mountains":
        add([(-5, -0.5), (-2, 4), (-0.5, 2), (1.5, 5.5), (5, -0.5), (-5, -0.5)])
        add([(0.8, 4.3), (1.2, 4.6), (1.5, 4.2), (1.9, 4.6), (2.2, 4.3)], "secondary")
        add(circle(-3, 6, 0.9), "accent")
    elif subject == "trees":
        for x, h in ((-3.5, 3), (-0.8, 4.6), (2.3, 3.6)):
            add([(x + 0.9, -0.5), (x + 0.9, h * 0.45)])
            add(circle(x + 0.9, h * 0.45 + 1.3, 1.35), "secondary")
        add([(-5, -0.5), (5, -0.5)])
    elif subject == "people":
        for i, x in enumerate((-3.4, -1.1, 1.2, 3.5)):
            colour = "accent" if i == 1 else "text"
            add(circle(x, 3.4, 0.65), colour)
            add([(x, 2.75), (x, 1), (x - 0.7, -0.5)], colour)
            add([(x, 1), (x + 0.7, -0.5)], colour)
            add([(x - 0.8, 1.7), (x, 2.3), (x + 0.8, 1.7)], colour)
    elif subject == "gears":
        for cx, cz, r, n, colour in ((-2.0, 3.0, 2.0, 12, "text"), (2.2, 2.0, 1.4, 8, "accent"), (1.2, 5.6, 1.0, 6, "secondary")):
            tooth = []
            for k in range(n):
                a = k * TAU / n
                for da, rr in ((0.0, 1.0), (0.2, 1.28), (0.55, 1.28), (0.75, 1.0)):
                    ang = a + da * TAU / n
                    tooth.append((cx + r * rr * math.cos(ang), cz + r * rr * math.sin(ang)))
            add(tooth + tooth[:1], colour)
            add(circle(cx, cz, r * 0.35), colour)
    elif subject == "shield":
        add([(0, 6.2), (3, 5.4), (3, 2.6), (0, -0.4), (-3, 2.6), (-3, 5.4), (0, 6.2)])
        add([(0, 5.4), (2.2, 4.8), (2.2, 2.9), (0, 0.8), (-2.2, 2.9), (-2.2, 4.8), (0, 5.4)], "secondary")
        add([(-1.1, 3.0), (-0.3, 2.1), (1.3, 4.3)], "accent")
    elif subject == "heart":
        add([(0, 0.4), (-1.3, 1.9), (-3, 3.3), (-3, 4.9), (-1.8, 6.0), (-0.6, 5.9), (0, 5.0),
             (0.6, 5.9), (1.8, 6.0), (3, 4.9), (3, 3.3), (1.3, 1.9), (0, 0.4)], "accent")
        add([(-4.8, 2.4), (-2.2, 2.4), (-1.4, 4.0), (-0.4, 0.4), (0.7, 3.4), (1.2, 2.4), (4.8, 2.4)], "text")
    elif subject == "screen":
        add(box(-4, 1.4, 8, 5.4))
        add([(-1, -0.2), (1, -0.2)], "secondary")
        add([(0, 1.4), (0, 0.6)], "secondary")
        for i, w in enumerate((5, 3.4, 4.4, 2.4)):
            add([(-3.4, 5.6 - i * 0.9), (-3.4 + w, 5.6 - i * 0.9)], ("accent", "secondary", "text", "accent")[i])
        add([(2.2, 1.9), (2.2, 2.6)], "accent")
    elif subject == "blocks":  # a bar chart
        add([(-4, 6), (-4, -0.5), (4.2, -0.5)])
        for i, h in enumerate((2, 3.2, 2.6, 4.4, 5.6)):
            add(box(-3.4 + i * 1.45, -0.5, 1.0, h), "accent" if i == 4 else "secondary")
    elif subject == "tunnel":  # a target with an arrow in it
        for r, colour in ((3.2, "text"), (2.1, "secondary"), (1.0, "accent")):
            add(circle(0, 2.5, r), colour)
        add([(4.2, 6.2), (0, 2.5)])
        add([(0.2, 3.5), (0, 2.5), (1.05, 2.65)])
    else:  # an idea: a light bulb with rays
        add(circle(0, 3, 2, start=-1.1, turn=TAU - 0.95))
        add([(-0.9, 1.2), (-0.8, 0), (0.8, 0), (0.9, 1.2)])
        for k in range(3):
            add([(-0.8, -0.4 - k * 0.35), (0.8, -0.4 - k * 0.35)], "secondary")
        for a in range(7):
            d = a * math.pi / 6
            add([(2.6 * math.cos(d), 3 + 2.6 * math.sin(d)), (3.5 * math.cos(d), 3 + 3.5 * math.sin(d))], "accent")
    return L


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


def marker(s, subject, rng, flat):
    lines = drawing(subject, rng)
    for i, (points, colour) in enumerate(lines):
        stroke(s, points, colour, 0.05 + i * min(1.6 / len(lines), 0.22), 0.35, flat=flat)
    # the presenter: stands bottom left, below the captions, and points up at the drawing
    parts = [circle(-3.4, -6.7, 0.45), [(-3.4, -7.15), (-3.4, -8.0), (-3.9, -8.65)], [(-3.4, -8.0), (-2.9, -8.65)],
             [(-3.4, -7.45), (-4.1, -7.9)]]
    figure = [stroke(s, p, "text", i * 0.08, 0.2, 0.11, flat) for i, p in enumerate(parts)]
    figure.append(stroke(s, [(0, 0), (0.85, 0.6)], "text", 0.3, 0.2, 0.11, flat))
    arm = figure[-1]
    arm.location = (-3.4, 0, -7.45)

    def wave(o, t, u, at, size, turn):
        o.rotation_euler = (0, -0.18 * math.sin(t * 3.2), 0)
    s.moves.append((arm, wave, arm.location.copy(), arm.scale.copy(), arm.rotation_euler.copy()))
    stroke(s, [(-4.9, -8.7), (4.9, -8.7)], "secondary", 0.0, 0.5, flat=flat)


def blocks_backdrop(s, rng, flat_add):
    """Bold shapes behind a vox scene: bars sliding in from the sides and a grid of dots."""
    for i, (z, h, colour) in enumerate(((7.4, 1.1, "accent"), (6.0, 0.45, "secondary"), (-3.6, 1.8, "secondary"), (-6.0, 0.6, "accent"))):
        side = -1 if i % 2 else 1

        def slide(o, t, u, at, size, turn, side=side, delay=i * 0.07):
            p = min(max((t - delay) / 0.4, 0), 1)
            o.location = (at.x + side * 11 * (1 - p) ** 3 + side * 0.5 * u, at.y, at.z)
        flat_add("cube", colour, (side * rng.uniform(1, 2.5), 14, z), (9, 0.1, h), slide)
    for x in range(-6, 7):
        for z in range(-5, 8):
            flat_add("ball", "dots", (x * 0.95, 16, z * 1.3), (0.12, 0.12, 0.12), None)
