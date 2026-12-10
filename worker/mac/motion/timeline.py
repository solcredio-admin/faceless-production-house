"""What is on screen at time t. Pure (no bpy), so it is testable and identical frames can be reused."""
import math

TRANSITION_S = 0.3


def ramp(t, start, dur):
    return min(max((t - start) / dur, 0.0), 1.0)


def r(x):
    return round(x, 3)


def pop(t, start):
    """135% down to 100% in 140 ms."""
    return r(1.35 - 0.35 * ramp(t, start, 0.14))


def counter_text(c, t):
    value = c["value"] * ramp(t, c["start"], min(0.7, c["end"] - c["start"]))
    return f"{c['prefix']}{value:,.{c['decimals']}f}{c['suffix']}"


def camera(scene, t):
    p = ramp(t, scene["start"], scene["end"] - scene["start"])
    move = scene["camera"]
    return {"x": r({"pan-left": 40 - 80 * p, "pan-right": -40 + 80 * p}.get(move, 0)),  # pixels
            "zoom": r({"push-in": 1 + 0.08 * p, "pull-out": 1.08 - 0.08 * p}.get(move, 1)),
            "yaw": r(-5 + 10 * p if move == "orbit" else 0)}  # degrees


def state(plan, t):
    """{"items": {key: props}, "camera": {...}}. Keys match the objects the renderer builds."""
    items = {}
    for i, block in enumerate(plan["text"]):
        if t >= block["end"]:
            continue
        for j, w in enumerate(block["words"]):
            if t < w["s"]:
                continue
            if block["animation"] == "pop-in":
                items[f"word{i}.{j}"] = {"scale": pop(t, w["s"]), "alpha": 1.0, "dy": 0}
            else:
                p = ramp(t, w["s"], 0.12)
                items[f"word{i}.{j}"] = {"scale": 1.0, "alpha": r(p), "dy": r(40 * (1 - p))}
    for i, c in enumerate(plan["counters"]):
        if c["start"] <= t < c["end"]:
            items[f"counter{i}"] = {"scale": pop(t, c["start"]), "alpha": 1.0, "dy": 0, "text": counter_text(c, t)}
    for i, c in enumerate(plan["callouts"]):
        if c["start"] <= t < c["end"]:
            items[f"callout{i}"] = {"scale": pop(t, c["start"]), "alpha": r(1 - ramp(t, c["end"] - 0.2, 0.2)), "dy": 0}

    scene = next((s for s in plan["scenes"] if s["start"] <= t < s["end"]), plan["scenes"][-1])
    cam = camera(scene, t)
    for s in plan["scenes"][1:]:  # transitions straddle the cut
        kind, p = s["transition"], (t - s["start"]) / TRANSITION_S + 0.5
        if kind == "cut" or not 0 < p < 1:
            continue
        if kind == "zoom":
            cam["zoom"] = r(cam["zoom"] + 0.15 * math.sin(math.pi * p))
        else:
            items["transition"] = {"kind": kind, "p": r(p)}
    # an empty frame looks the same wherever the camera is
    return {"items": items, "camera": cam if items else None}
