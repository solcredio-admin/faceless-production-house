"""Render a 10 second hook with one count-up and report seconds per frame and total time.

CLI: python benchmark.py [--style vox-explainer] [--engine eevee|cycles] [--mov] [--out DIR]
Without --out the frames go to a temporary folder that is removed afterwards.
"""
import argparse, sys, tempfile
from pathlib import Path

from render_motion import render  # first: puts backend/worker on the path
from motion_plan import build_plan

HOOK = "This probe has been flying for decades."
NEXT = "It is now 24 billion kilometres away and still calling home."


def sample_plan(style="vox-explainer"):
    spoken = [(w, 0.2 + 0.4 * i) for i, w in enumerate(HOOK.split())]
    spoken += [(w, 4.0 + 0.5 * i) for i, w in enumerate(NEXT.split())]
    words = [{"w": w, "s": round(s, 2), "e": round(s + 0.35, 2)} for w, s in spoken]
    board = {"scenes": [{"scene": 1, "narration": HOOK, "highlight_words": []},
                        {"scene": 2, "narration": NEXT, "highlight_words": []}]}
    return build_plan(style, board, words, 10.0)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--style", default="vox-explainer")
    ap.add_argument("--engine", choices=["eevee", "cycles"])
    ap.add_argument("--mov", action="store_true")
    ap.add_argument("--out")
    a = ap.parse_args()
    plan = sample_plan(a.style)
    plan["engine"] = a.engine or plan["engine"]
    with tempfile.TemporaryDirectory() as tmp:
        try:
            m = render(plan, a.out or Path(tmp) / "out", a.mov)
        except (RuntimeError, ValueError) as e:
            sys.exit(f"ERROR: {e}")
    print(f"style {a.style}, engine {plan['engine']}, Blender {m['blender_version']}, {m['format']}")
    print(f"frames:                    {m['frame_count']} ({m['frames_rendered']} rendered, {m['frames_reused']} identical copies)")
    print(f"seconds per rendered frame: {m['render_seconds'] / m['frames_rendered']:.3f}")
    print(f"seconds per output frame:   {m['total_seconds'] / m['frame_count']:.3f}")
    print(f"total time:                 {m['total_seconds']:.1f} s")


if __name__ == "__main__":
    main()
