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


def hook_events(words, end, accent, style):
    """words: [(w, s, e)] of the first sentence. One event per spoken word; text grows, newest word pops. Pure."""
    ev = []
    texts = [clean(x.upper()) for x, _, _ in words]
    lines = wrap_lines(texts)
    for k, (w, s, _) in enumerate(words):
        until = words[k + 1][1] if k + 1 < len(words) else end
        out = ""
        for i in range(k + 1):
            x = texts[i]
            if len(x) > HOOK_LINE_CHARS:  # a single very long word: squeeze it to fit
                x = r"{\fscx%d}" % int(100 * HOOK_LINE_CHARS / len(x)) + x + r"{\fscx100}"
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


def build(words, scenes, scene_bounds, brand, style):
    """Pure: returns ASS event tuples (style, start, end, text)."""
    first_end = next((i for i, (w, _, _) in enumerate(words) if re.search(r"[.!?]$", w)), min(len(words) - 1, 12))
    hook = words[:first_end + 1]
    ev = hook_events(hook, min(scene_bounds[0][1], hook[-1][2] + 0.8), brand["accent"], style)  # clear before captions start
    hook_end = max((e for _, _, e, _ in ev), default=0.0)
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
            if s < used_until:
                continue  # one graphic at a time
            if num:
                ev += counter_events(*num, s)
                used_until = s + 2.2
            else:
                txt = clean(w.strip(".,;:!?").upper())
                anim = (r"{\fad(120,220)\fscx60\fscy60\t(0,160,\fscx112\fscy112)\t(160,300,\fscx100\fscy100)}" if style == "pop"
                        else r"{\fad(150,250)\move(540,240,540,300,0,250)}")
                ev.append(("Callout", s, min(s + 1.6, b), anim + txt))
                used_until = s + 1.8
    return ev


def ass(events, brand, W, H):
    acc, txt = bgr(brand["accent"]), bgr(brand["text"])
    head = (f"[Script Info]\nScriptType: v4.00+\nPlayResX: {W}\nPlayResY: {H}\nWrapStyle: 2\n\n[V4+ Styles]\n"
            "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, "
            "ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding\n"
            f"Style: Hook,Anton,140,{txt},{acc},&H00000000,&H78000000,0,0,0,0,100,100,1,0,1,6,4,5,80,80,0,1\n"
            f"Style: Callout,Anton,104,{acc},{acc},&H00000000,&H78000000,0,0,0,0,100,100,1,0,1,6,4,8,80,80,300,1\n"
            f"Style: Counter,Anton,190,{acc},{acc},&H00000000,&H78000000,0,0,0,0,100,100,0,0,1,8,5,8,80,80,260,1\n\n"
            "[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n")
    pos = {"Hook": r"{\pos(540,760)}"}
    return head + "\n".join(f"Dialogue: 1,{t(s)},{t(e)},{st},,0,0,0,,{pos.get(st, '')}{x}" for st, s, e, x in events) + "\n"


def animate(payload):
    pid = payload["production_id"]
    from render import scene_times
    with db() as c:
        cfg = c.execute("SELECT value FROM settings WHERE key='render'").fetchone()[0]
        board = json.loads(latest(c, pid, "storyboard")[0].read_text())
        words = [(w["w"], w["s"], w["e"]) for w in json.loads(latest(c, pid, "words")[0].read_text())]
        _, nmeta = latest(c, pid, "narration")
        strat = c.execute("SELECT ch.strategy FROM productions p JOIN channels ch ON ch.id=p.channel_id WHERE p.id=%s", (pid,)).fetchone()[0]
        style = strat.get("animation_style", "pop")
        bounds = scene_times(board["scenes"], [{"s": s} for _, s, _ in words], float(nmeta["duration_s"]))
        events = build(words, board["scenes"], bounds, strat["brand"], style)
        save_artifact(c, pid, "motion", "assets/motion-v{v}.ass", ass(events, strat["brand"], cfg["width"], cfg["height"]),
                      {"events": len(events), "style": style,
                       "counters": sum(1 for e in events if e[0] == "Counter"), "callouts": sum(1 for e in events if e[0] == "Callout")})
        set_status(c, pid, "rendering", {"motion_events": len(events)})
        return {"production_id": pid, "events": len(events), "style": style}
