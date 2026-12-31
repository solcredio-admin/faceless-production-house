"""How the Host and Agy act. Plain numbers, no Blender, so the tests can check every gesture.

A pose is a tuple of offsets from rest. t is seconds. Beats blend into each other, so nothing snaps except the camera."""
import math

BLEND_S = 0.35


def beat_at(beats, t):
    """The beat playing at t seconds into the scene: (index, seconds into it)."""
    k = max((i for i, b in enumerate(beats) if b["t"] <= t), default=0)
    return k, max(t - beats[k]["t"], 0.0)


def ease(p):
    p = min(max(p, 0.0), 1.0)
    return p * p * (3 - 2 * p)


def host(gesture, t):
    """lean, sway, rise | head nod, tilt, turn | left arm swing, out, elbow | right arm swing, out, elbow. Negative swing lifts the hand forward."""
    s, c = math.sin, math.cos
    breath = 0.02 * s(t * 2.0)
    body, head = [0.04 + breath, 0.0, breath], [0.03 * s(t * 1.3), 0.04 * s(t * 0.9), 0.06 * s(t * 0.7)]
    left, right = [-0.45, 0.10, -0.95], [-0.45, 0.10, -0.95]  # hands on the lap
    if gesture == "talk":
        body[0], head = 0.10 + breath, [0.09 * s(t * 5.1), 0.07 * s(t * 3.1), 0.10 * s(t * 2.3)]
        left, right = [-0.75 + 0.22 * s(t * 4.3), 0.22, -1.15 + 0.35 * s(t * 5.2)], [-0.85 + 0.28 * c(t * 3.9), 0.25, -1.2 + 0.4 * c(t * 4.7)]
    elif gesture == "point_up":
        right, head = [-2.45, 0.12, -0.35 + 0.12 * s(t * 7)], [-0.08, 0.08, 0.0]
    elif gesture == "point_prop":
        right, head = [-2.15 + 0.08 * s(t * 5), 0.30, -0.15], [-0.32, 0.0, 0.25]
    elif gesture == "look_prop":
        head = [-0.38 + 0.03 * s(t * 1.7), 0.05, 0.28]
    elif gesture == "shrug":
        body[2], head = 0.07, [0.0, 0.22, 0.0]
        left, right = [-0.65, 0.60, -1.55], [-0.65, 0.60, -1.55]
    elif gesture in ("lean_in", "loom"):
        body[0], head = 0.34 + breath, [-0.22, 0.05 * s(t * 2), 0.0]
        left = right = [-0.95, 0.12, -0.8]
    elif gesture == "facepalm":
        body[0], head, right = 0.16, [0.36, 0.0, 0.10 * s(t * 3)], [-1.75, -0.42, -2.15]
    elif gesture == "wave":
        right, head = [-2.65, 0.35 + 0.35 * s(t * 11), -0.30], [-0.05, 0.12, 0.0]
    elif gesture == "nod":
        head = [0.10 + 0.20 * s(t * 8), 0.0, 0.0]
    elif gesture == "shake_head":
        head = [0.05, 0.0, 0.34 * s(t * 8)]
    elif gesture == "think":
        right, head = [-1.25, -0.25, -1.90], [-0.12, 0.18, 0.12 * s(t * 1.2)]
    elif gesture in ("throw_hands", "spin"):
        body[2], head = 0.05, [-0.18, 0.0, 0.10 * s(t * 6)]
        left = right = [-2.45 + 0.18 * s(t * 9), 0.50, -0.35]
    elif gesture == "recoil":
        body[0], head = -0.24, [0.06, 0.0, 0.05 * s(t * 14)]
        left = right = [-1.25, 0.35, -1.35]
    return (*body, *head, *left, *right)


def agy(gesture, t):
    """x, y, z | pitch, roll, yaw | grow | left fin swing, out | right fin swing, out. Always hovering."""
    s, c = math.sin, math.cos
    at, turn, grow = [0.0, 0.0, 0.10 * s(t * 2.4)], [0.03 * s(t * 1.7), 0.05 * s(t * 1.1), 0.05 * s(t * 0.8)], 1.0
    left, right = [0.10 * s(t * 2.4), 0.05], [0.10 * s(t * 2.4 + 0.6), 0.05]
    if gesture == "talk":
        turn = [0.07 * s(t * 4.2), 0.08 * s(t * 3.0), 0.09 * s(t * 2.3)]
        left, right = [-0.5 + 0.5 * s(t * 5.6), 0.22], [-0.5 + 0.5 * c(t * 5.0), 0.22]
    elif gesture == "point_up":
        at[2] += 0.12
        right = [-2.5 + 0.12 * s(t * 7), 0.30]
    elif gesture == "point_prop":
        turn, left = [-0.20, 0.10, -0.12], [-2.3 + 0.10 * s(t * 5), 0.45]
    elif gesture == "look_prop":
        turn = [-0.26, 0.05, -0.20]
    elif gesture == "shrug":
        turn[1], left, right = 0.16, [-0.4, 0.85], [-0.4, 0.85]
    elif gesture == "lean_in":
        at[1], turn[0] = -0.30, 0.24
    elif gesture == "loom":  # the quiet dread: rises, swells and tips over the Host
        at[1], at[2], turn[0], grow = -0.38, at[2] + 0.30, 0.26, 1.16
        left = right = [-0.25, 0.70]
    elif gesture == "facepalm":
        at[2], turn, right = at[2] - 0.14, [0.32, -0.08, 0.0], [-2.0, -0.35]
    elif gesture == "wave":
        right = [-2.6, 0.45 + 0.35 * s(t * 11)]
    elif gesture == "nod":
        turn[0] = 0.08 + 0.18 * s(t * 8)
    elif gesture == "shake_head":
        turn[2] = 0.32 * s(t * 8)
    elif gesture == "think":
        turn[1], turn[0] = 0.22, -0.10
    elif gesture == "throw_hands":
        at[2] += 0.16 * abs(s(t * 7))
        left = right = [-2.5 + 0.2 * s(t * 9), 0.50]
    elif gesture == "recoil":
        at[1], turn[0] = 0.34, -0.26
        left = right = [-0.9, 0.40]
    elif gesture == "spin":
        left = right = [-0.2, 0.75]
    return (*at, *turn, grow, *left, *right)


def acting(pose, beats, key, t):
    """The blended pose at t: this beat's gesture eased in from the last one's."""
    k, into = beat_at(beats, t)
    now = pose(beats[k][key], t)
    if not k or into >= BLEND_S:
        return now
    p = ease(into / BLEND_S)
    return tuple(a + (b - a) * p for a, b in zip(pose(beats[k - 1][key], t), now))


def spin_turn(beats, key, t):
    """Agy's full turn when a beat says spin: 0 to one turn in 0.9 s."""
    k, into = beat_at(beats, t)
    return math.tau * ease(into / 0.9) if beats[k][key] == "spin" else 0.0
