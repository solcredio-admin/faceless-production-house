"""Draws the text layer of a motion plan (hook words, count-ups, callouts, transitions) as transparent PNG frames.

Flat text needs no 3D: on emeruth Blender took 26 s for each of about 650 frames, this takes a fraction of a second."""
import math, os, shutil, time
from functools import lru_cache

from PIL import Image, ImageDraw, ImageFont

from timeline import state

HOOK_PX, COUNTER_PX, CALLOUT_PX, MAX_LINE_PX, MAX_HOOK_PX = 230, 440, 180, 920, 850
EM = 0.5724  # these sizes are Blender font sizes; Anton drawn by Pillow needs this much of them to be equally wide


class Layer:
    def __init__(self, plan, fonts):
        self.plan, self.W, self.H = plan, plan["width"], plan["height"]
        self.pal, lay = plan["palette"], plan.get("layout", {})
        self.max_line = lay.get("max_line_px", MAX_LINE_PX)
        path = fonts[plan["fonts"]["display"]]
        self.font = lru_cache(maxsize=256)(lambda size: ImageFont.truetype(path, size))
        self.labels = {}  # key: text, size, colour, x, baseline y, fit, boxed
        for i, block in enumerate(plan["text"]):
            self.hook(i, block["words"], lay.get("hook_px", HOOK_PX), lay.get("hook_max_px", MAX_HOOK_PX), lay.get("hook_y", 760))
        for i, c in enumerate(plan["counters"]):
            final = f"{c['prefix']}{c['value']:,.{c['decimals']}f}{c['suffix']}"  # sized to the final value so the digits don't pulse
            self.add(f"counter{i}", final, lay.get("counter_px", COUNTER_PX), "accent", lay.get("counter_y", 760))
        for i, c in enumerate(plan["callouts"]):
            boxed = plan.get("block_highlight", False)
            self.add(f"callout{i}", c["text"], CALLOUT_PX, "bg" if boxed else "accent", lay.get("callout_y", 560), boxed)

    def width(self, text, px):
        box = self.font(1000).getbbox(text, anchor="ls")
        return max((box[2] - box[0]) * px * EM / 1000, 1)

    def add(self, key, text, px, colour, y, boxed=False):
        self.labels[key] = (text, px, colour, self.W / 2, y, min(1.0, self.max_line / self.width(text, px)), boxed)

    def hook(self, i, words, px, max_px, centre_y):
        """Words keep fixed places, wrapped by measured width, centred on hook_y."""
        base, size = [self.width(w["w"], px) for w in words], 1.0
        while True:  # shrink a long hook until the block clears the app's top and side controls
            widths = [min(w * size, self.max_line) for w in base]
            space, line_h, lines, used = px * size * 0.22, px * size * 1.1, [[]], 0.0
            for j, w in enumerate(widths):
                if lines[-1] and used + space + w > self.max_line:
                    lines.append([])
                    used = 0.0
                used += (space if lines[-1] else 0) + w
                lines[-1].append(j)
            if len(lines) * line_h <= max_px or size <= 0.5:
                break
            size -= 0.05
        for n, line in enumerate(lines):
            x = (self.W - sum(widths[j] for j in line) - space * (len(line) - 1)) / 2
            for j in line:
                self.labels[f"word{i}.{j}"] = (words[j]["w"], px, "text", x + widths[j] / 2, centre_y + (n - (len(lines) - 1) / 2) * line_h,
                                               widths[j] / base[j], False)
                x += widths[j] + space

    def draw(self, st):
        frame = Image.new("RGBA", (self.W, self.H))
        cam = st["camera"] or {"x": 0, "zoom": 1}
        for key, props in st["items"].items():
            if key == "transition":
                continue
            text, px, colour, x, y, fit, boxed = self.labels[key]
            scale = fit * props["scale"] * cam["zoom"]
            size, text = px * scale, props.get("text", text)
            x = self.W / 2 + (x - cam["x"] - self.W / 2) * cam["zoom"]
            y = self.H / 2 + (y + props["dy"] - self.H / 2) * cam["zoom"]
            layer = Image.new("RGBA", frame.size)
            pen, font = ImageDraw.Draw(layer), self.font(round(size * EM, 1))
            if boxed:
                half, mid = (self.width(text, px) + px * 0.5) * scale / 2, y - size * 0.26
                pen.rectangle((x - half, mid - size * 0.625, x + half, mid + size * 0.625), fill=self.pal["accent"])
            else:  # a drop shadow, readable over any picture
                pen.text((x + size * 0.04, y + size * 0.04), text, font=font, fill=(0, 0, 0, 153), anchor="ms")
            face = Image.new("RGBA", frame.size)
            ImageDraw.Draw(face).text((x, y), text, font=font, fill=self.pal[colour], anchor="ms")
            layer.alpha_composite(face)
            if props["alpha"] < 1:
                layer.putalpha(layer.getchannel("A").point(lambda a: round(a * props["alpha"])))
            frame.alpha_composite(layer)
        if tr := st["items"].get("transition"):
            frame.alpha_composite(self.transition(tr["kind"], tr["p"]))
        return frame

    def transition(self, kind, p):
        W, H, layer = self.W, self.H, Image.new("RGBA", (self.W, self.H))
        pen, colour, travel = ImageDraw.Draw(layer), self.pal["accent"], 1 - 2 * p
        if kind == "draw-on":
            pen.rectangle((0, H / 2 - 12, W * p, H / 2 + 12), fill=colour)
            return layer
        dx, dy = (-W * 1.3 * travel if kind == "wipe" else 0), (H * 1.3 * travel if kind == "slide" else 0)
        pen.rectangle((dx - W * 0.15, dy - H * 0.15, dx + W * 1.15, dy + H * 1.15), fill=colour)
        if kind == "crossfade":
            layer.putalpha(round(255 * 0.85 * math.sin(math.pi * p)))
        return layer


def render_frames(plan, fonts, frames_dir):
    """One PNG per frame; a frame equal to the one before it is linked, not drawn. Returns counts and seconds."""
    layer, started = Layer(plan, fonts), time.perf_counter()
    previous, previous_file, drawn = None, None, 0
    count = round(plan["duration_s"] * plan["fps"])
    for n in range(count):
        out, st = frames_dir / f"{n + 1:05d}.png", state(plan, n / plan["fps"])
        if st == previous:
            try:
                os.link(previous_file, out)
            except OSError:
                shutil.copyfile(previous_file, out)
        else:
            layer.draw(st).save(out, compress_level=1)
            drawn += 1
        previous, previous_file = st, out
    return {"rendered": drawn, "reused": count - drawn, "render_seconds": round(time.perf_counter() - started, 3)}
