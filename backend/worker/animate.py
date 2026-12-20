"""Animation worker: a motion-graphics layer timed to the narration, written as ASS and burned in by FFmpeg.

Owner feedback (2026-11-28): "no need to put header text always, just for the start, then animate accordingly
from the script" and "the header must align with the text". So:
  - hook:     the opening sentence builds word by word exactly as it is spoken (newest word pops in)
  - callouts: key names pop up at the moment they are spoken (later scenes, no static headers)
  - counters: spoken numbers count up on screen
Style varies per channel (strategy.animation_style). Deterministic; no LLM; CPU cost is negligible (libass).
"""
import json, re

from production import db, latest, save_artifact, set_status

YEAR = re.compile(r"^(1[0-9]{3}|20[0-9]{2})s?$")


def bgr(hex_color):
    h = hex_color.lstrip("#").upper()
    return f"&H00{h[4:6]}{h[2:4]}{h[0:2]}"


def t(sec):
    h, r = divmod(max(sec, 0), 3600); m, s = divmod(r, 60)
    return f"{int(h)}:{int(m):02d}:{s:05.2f}"


def clean(w):
    return re.sub(r"[\u2014\u2013]", ",", re.sub(r"[{}\\]", "", w))  # no em/en dashes on screen


HOOK_LINE_CHARS = 14   # Anton (condensed) at 140 px: 14 chars ≈ 880 px, inside the 1080 px frame with margins


def wrap_lines(words, max_chars=HOOK_LINE_CHARS):
    """Greedy wrap by length (owner: header was clipping at the sides). Returns line index per word. Pure."""
    line, used, out = 0, 0, []
    for w in words:
        n = len(w)
        if used and used + 1 + n > max_chars:
            line, used = line + 1, 0
        used += n + (1 if used else 0)
        out.append(line)
    return out


def hook_events(words, end, accent, style, max_chars=HOOK_LINE_CHARS):
    """words: [(w, s, e)] of the first sentence. One event per spoken word; text grows, newest word pops. Pure."""
    ev = []
    texts = [clean(x.upper()) for x, _, _ in words]
    lines = wrap_lines(texts, max_chars)
    for k, (w, s, _) in enumerate(words):
        until = words[k + 1][1] if k + 1 < len(words) else end
        out = ""
        for i in range(k + 1):
            x = texts[i]
            if len(x) > max_chars:  # a single very long word: squeeze it to fit
                x = r"{\fscx%d}" % int(100 * max_chars / len(x)) + x + r"{\fscx100}"
            if i == k:
                pop = r"{\fscx135\fscy135\t(0,140,\fscx100\fscy100)}" if style == "pop" else r"{\alpha&HFF&\t(0,120,\alpha&H00&)}"
                x = pop + x
            sep = "" if i == 0 else ("\\N" if lines[i] != lines[i - 1] else " ")
            out += sep + x
        ev.append(("Hook", s, until, out))
    return ev


def number_value(w):
    m = re.fullmatch(r"\$?([\d,]+(?:\.\d+)?)(%|[a-zA-Z]*)?[.,;:!?]?", w)
    if not m or YEAR.match(w.strip(".,;:!?")):
        return None
    try:
        v = float(m.group(1).replace(",", ""))
    except ValueError:
        return None
    return (v, m.group(2) or "", w.startswith("$")) if 1 < v <= 10_000_000 else None


def counter_events(value, suffix, dollar, s, steps=12, dur=0.7, hold=1.4):
    """A count-up from 0 to value, then hold. Pure."""
    ev = []
    for i in range(steps + 1):
        v = value * i / steps
        txt = (f"{v:,.1f}" if value % 1 else f"{int(round(v)):,}")
        a, b = s + dur * i / steps, (s + dur * (i + 1) / steps) if i < steps else s + dur + hold
        ev.append(("Counter", a, b, ("$" if dollar else "") + txt + suffix))
    return ev


def edit_cues(sc):
    """(time, number or None, text) for the cues an edit-decision scene asks for, in time order."""
    m = sc["motion"]
    return sorted([(c["at_s"], number_value(c["word"]), c["word"]) for c in m["count_ups"]] +
                  [(c["at_s"], None, c["text"]) for c in m["callouts"] + m["word_pops"]], key=lambda x: x[0])


CARD_S = 2.2


def cards(board, bounds):
    """Text blocks that are written, not spoken, as [(start, end, [(word, start, end)])]: an episode's chapter titles and
    the hook card of a Short cut from an episode. Pure. bounds: scene_times of the board."""
    if board.get("hook_card"):
        found = [(0.0, min(3.0, bounds[-1][1]), board["hook_card"])]
    else:
        firsts = {}
        for sc, (start, _) in zip(board["scenes"], bounds):
            firsts.setdefault(sc.get("chapter"), start)
        found = [(round(firsts[n] + 0.05, 3), round(firsts[n] + 0.05 + CARD_S, 3), ch["title"])
                 for n, ch in enumerate(board.get("chapters") or []) if n and n in firsts]  # the cold open shows its spoken hook
    return [(a, b, [(w, round(a + 0.08 * i, 3), b) for i, w in enumerate(text.split())]) for a, b, text in found]


def under_card(at, shown):
    """A count-up or callout (up to 2.2 s) starting here would run into a card."""
    return any(a - 2.2 < at < b for a, b, _ in shown)


def build(words, scenes, scene_bounds, brand, style, shown=(), opening=True, W=1080):
    """Pure: returns ASS event tuples (style, start, end, text). shown: cards(); opening: draw the spoken hook."""
    first_end = next((i for i, (w, _, _) in enumerate(words) if re.search(r"[.!?]$", w)), min(len(words) - 1, 12))
    hook = words[:first_end + 1]
    chars = HOOK_LINE_CHARS * W // 1080
    ev = hook_events(hook, min(scene_bounds[0][1], hook[-1][2] + 0.8), brand["accent"], style, chars) if opening else []  # clear before captions start
    hook_end = max((e for _, _, e, _ in ev), default=0.0)
    for _, end, card in shown:
        ev += hook_events(card, end, brand["accent"], style, chars)
    k, used_until = 0, 0.0
    for sc, (a, b) in zip(scenes, scene_bounds):
        n = len(sc["narration"].split())
        sw = words[k:k + n]
        k += n
        if "motion" in sc:
            found, used_until = edit_cues(sc), max(used_until, hook_end)
        elif sc["scene"] == 1:
            continue
        else:
            keys = {x.lower().strip(".,;:!?") for x in sc.get("highlight_words", [])}
            found = [(s, number_value(w), w) for w, s, e in sw
                     if number_value(w) or (w.lower().strip(".,;:!?'’s") in keys and len(w) > 3)]
        for s, num, w in found:
            if s < used_until or under_card(s, shown):
                continue  # one graphic at a time
            if num:
                ev += counter_events(*num, s)
                used_until = s + 2.2
            else:
                txt = clean(w.strip(".,;:!?").upper())
                anim = (r"{\fad(120,220)\fscx60\fscy60\t(0,160,\fscx112\fscy112)\t(160,300,\fscx100\fscy100)}" if style == "pop"
                        else r"{\fad(150,250)\move(%d,240,%d,300,0,250)}" % (W // 2, W // 2))
                ev.append(("Callout", s, min(s + 1.6, b), anim + txt))
                used_until = s + 1.8
    return ev


def _vox_card(W, y0, bw, bh, accent_bgr, start, end):
    """Vox-style editorial paper-cutout backing card + left accent stripe drawn as ASS vector shapes."""
    x0 = (W - bw) // 2
    r = 18
    stripe_w = 18
    # Dark editorial card with soft alpha (&H24 = ~86% opaque)
    bg = (
        f"{{\\p1\\fad(120,180)\\c&H221A16&\\alpha&H24&}}"
        f"m {x0 + r} {y0} l {x0 + bw - r} {y0} b {x0 + bw} {y0} {x0 + bw} {y0} {x0 + bw} {y0 + r} "
        f"l {x0 + bw} {y0 + bh - r} b {x0 + bw} {y0 + bh} {x0 + bw} {y0 + bh} {x0 + bw - r} {y0 + bh} "
        f"l {x0 + r} {y0 + bh} b {x0} {y0 + bh} {x0} {y0 + bh} {x0} {y0 + bh - r} "
        f"l {x0} {y0 + r} b {x0} {y0} {x0} {y0} {x0 + r} {y0}{{\\p0}}"
    )
    # Bold Vox left accent bar
    bar = (
        f"{{\\p1\\fad(120,180)\\c{accent_bgr}\\alpha&H00&}}"
        f"m {x0} {y0 + r} l {x0 + stripe_w} {y0 + r} l {x0 + stripe_w} {y0 + bh - r} "
        f"l {x0} {y0 + bh - r}{{\\p0}}"
    )
    return [
        f"Dialogue: 0,{t(start)},{t(end)},VoxCard,,0,0,0,,{{\\pos(0,0)}}{bg}",
        f"Dialogue: 0,{t(start)},{t(end)},VoxCard,,0,0,0,,{{\\pos(0,0)}}{bar}",
    ]


def ass(events, brand, W, H):
    acc, txt = bgr(brand["accent"]), bgr(brand["text"])
    head = (f"[Script Info]\nScriptType: v4.00+\nPlayResX: {W}\nPlayResY: {H}\nWrapStyle: 2\n\n[V4+ Styles]\n"
            "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, "
            "ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding\n"
            f"Style: VoxCard,DejaVu Sans,10,&H24221A16,&H24221A16,&H00000000,&H00000000,0,0,0,0,100,100,0,0,1,0,0,7,0,0,0,1\n"
            f"Style: Hook,Anton,140,{txt},{acc},&H00000000,&H78000000,0,0,0,0,100,100,1,0,1,6,4,5,80,80,0,1\n"
            f"Style: Callout,Anton,100,{txt},{acc},&H00000000,&H78000000,0,0,0,0,100,100,2,0,1,5,3,8,80,80,295,1\n"
            f"Style: Counter,Anton,176,{acc},{acc},&H00000000,&H78000000,0,0,0,0,100,100,0,0,1,7,4,8,80,80,255,1\n\n"
            "[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n")
    pos = {"Hook": r"{\pos(%d,%d)}" % (W // 2, int(H * 0.365))}
    lines = []
    # Subtle Vox top editorial accent rule framing the upper safe zone
    total_end = max((e for _, _, e, _ in events), default=0.0)
    if total_end > 0:
        margin_x = int(W * 0.08)
        rule_y = int(H * 0.068)
        rule_w = W - 2 * margin_x
        rule = f"{{\\p1\\c{acc}\\alpha&H45&}}m {margin_x} {rule_y} l {margin_x + rule_w} {rule_y} l {margin_x + rule_w} {rule_y + 7} l {margin_x} {rule_y + 7}{{\\p0}}"
        lines.append(f"Dialogue: 0,{t(0)},{t(total_end + 1.0)},VoxCard,,0,0,0,,{{\\pos(0,0)}}{rule}")
    # Group contiguous Counter steps under one steady Vox card so the card doesn't flicker between ticks
    counter_runs = []
    for st, s, e, x in events:
        if st == "Counter":
            if counter_runs and s <= counter_runs[-1][1] + 0.15:
                counter_runs[-1] = (counter_runs[-1][0], max(counter_runs[-1][1], e), max(counter_runs[-1][2], len(re.sub(r"\{[^}]*\}", "", x))))
            else:
                counter_runs.append((s, e, len(re.sub(r"\{[^}]*\}", "", x))))
    for cs, ce, clen in counter_runs:
        bw = min(W - 140, max(360, clen * 98 + 140))
        lines += _vox_card(W, 240, bw, 220, acc, cs, ce)
    for st, s, e, x in events:
        if st == "Callout":
            plain = re.sub(r"\{[^}]*\}", "", x)
            bw = min(W - 140, max(380, len(plain) * 56 + 130))
            lines += _vox_card(W, 280, bw, 146, acc, s, e)
        lines.append(f"Dialogue: 1,{t(s)},{t(e)},{st},,0,0,0,,{pos.get(st, '')}{x}")
    return head + "\n".join(lines) + "\n"


def animate(payload):
    pid = payload["production_id"]
    from render import frame, scene_times
    with db() as c:
        cfg = c.execute("SELECT value FROM settings WHERE key='render'").fetchone()[0]
        board = json.loads(latest(c, pid, "storyboard")[0].read_text())
        words = [(w["w"], w["s"], w["e"]) for w in json.loads(latest(c, pid, "words")[0].read_text())]
        _, nmeta = latest(c, pid, "narration")
        strat, fmt = c.execute("SELECT ch.strategy, p.format FROM productions p JOIN channels ch ON ch.id=p.channel_id WHERE p.id=%s", (pid,)).fetchone()
        cfg = frame(cfg, fmt)
        style = strat.get("animation_style", "pop")
        bounds = scene_times(board["scenes"], [{"s": s} for _, s, _ in words], float(nmeta["duration_s"]))
        events = build(words, board["scenes"], bounds, strat["brand"], style, cards(board, bounds),
                       opening=not board.get("hook_card"), W=cfg["width"])
        save_artifact(c, pid, "motion", "assets/motion-v{v}.ass", ass(events, strat["brand"], cfg["width"], cfg["height"]),
                      {"events": len(events), "style": style,
                       "counters": sum(1 for e in events if e[0] == "Counter"), "callouts": sum(1 for e in events if e[0] == "Callout")})
        set_status(c, pid, "rendering", {"motion_events": len(events)})
        return {"production_id": pid, "events": len(events), "style": style}
