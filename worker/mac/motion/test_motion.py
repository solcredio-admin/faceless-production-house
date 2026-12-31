import json
import os
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from PIL import Image

import render_motion
import text_layer
from benchmark import sample_plan
from motion_plan import validate
from timeline import state


class Plan(unittest.TestCase):
    def test_hook_countup_and_scenes(self):
        p = sample_plan()
        self.assertEqual([w["w"] for w in p["text"][0]["words"]][:2], ["THIS", "PROBE"])
        self.assertEqual([(c["value"], c["decimals"]) for c in p["counters"]], [(24.0, 0)])
        self.assertEqual([s["camera"] for s in p["scenes"]], ["push-in", "static"])
        self.assertEqual([s["transition"] for s in p["scenes"]], ["cut", "cut"])

    def test_bad_plans_are_rejected(self):
        for change in ({"width": 720}, {"engine": "workbench"}, {"callouts": [{"start": 1, "end": 2, "text": "A—B"}]},
                       {"callouts": [{"start": 2, "end": 2, "text": "A"}]}):
            with self.assertRaises(ValueError, msg=change):
                validate({**sample_plan(), **change})


class Timeline(unittest.TestCase):
    def test_words_appear_when_spoken_and_counter_lands_on_the_value(self):
        p = sample_plan()
        start = p["counters"][0]["start"]
        self.assertEqual(list(state(p, 0.3)["items"]), ["word0.0"])
        self.assertEqual(state(p, start + 1.0)["items"]["counter0"]["text"], "24")
        self.assertEqual(state(p, 9.9), {"items": {}, "camera": None})

    def test_transition_straddles_the_cut(self):
        p = sample_plan()
        p["scenes"][1]["transition"] = "wipe"
        self.assertEqual(state(p, p["scenes"][1]["start"])["items"]["transition"], {"kind": "wipe", "p": 0.5})


class Guards(unittest.TestCase):
    def test_blender_version_mismatch_fails(self):
        with mock.patch.object(render_motion.subprocess, "run", return_value=mock.Mock(stdout="Blender 4.2.0\n")):
            with self.assertRaisesRegex(RuntimeError, "MISMATCH"):
                render_motion.blender_path()

    def test_only_listed_unchanged_fonts_load(self):
        self.assertEqual(len(render_motion.font_files(["Anton", "DejaVu Sans"])), 2)
        with self.assertRaisesRegex(RuntimeError, "not listed"):
            render_motion.font_files(["Proxima Nova"])
        with tempfile.TemporaryDirectory() as tmp:
            for f in (render_motion.HERE.parents[2] / "fonts").iterdir():
                shutil.copy(f, tmp)
            (Path(tmp) / "Anton-Regular.ttf").write_bytes(b"swapped")
            with mock.patch.dict(os.environ, {"FPHOUSE_FONTS_DIR": tmp}), self.assertRaisesRegex(RuntimeError, "checksum"):
                render_motion.font_files(["Anton"])


class Backdrop(unittest.TestCase):
    def test_drawn_on_twos_and_an_interrupted_render_continues(self):
        plan, asked = {**sample_plan(), "duration_s": 0.3}, []

        def blender(stop_after=99):
            def run(cmd, **_):
                job = json.loads(Path(cmd[-1]).read_text())
                asked.append(job["frames"])
                for n in job["frames"][:stop_after]:
                    (Path(job["frames_dir"]) / f"{n:05d}.jpg").write_text(str(n))
                return mock.Mock(returncode=0 if stop_after == 99 else 1)
            return mock.patch.object(render_motion.subprocess, "run", run)

        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(render_motion, "blender_path", return_value="blender"):
            out = Path(tmp) / "backdrop"
            with blender(stop_after=2), self.assertRaisesRegex(RuntimeError, "2/5 frames"):
                render_motion.render_backdrop(plan, out)
            with blender():
                render_motion.render_backdrop(plan, out)
                self.assertEqual([p.read_text() for p in sorted(out.glob("*.jpg"))], list("113355779"))
                render_motion.render_backdrop(plan, out)                               # nothing left to draw
                self.assertEqual(asked, [[1, 3, 5, 7, 9], [5, 7, 9]])
                render_motion.render_backdrop({**plan, "look": "clay"}, out)           # another design starts again
                self.assertEqual(asked[-1], [1, 3, 5, 7, 9])
                render_motion.render_backdrop(plan, Path(tmp) / "stills", only=[4, 2])
                self.assertEqual(asked[-1], [2, 4])


class TextLayer(unittest.TestCase):
    def test_text_stays_inside_the_frame_and_repeats_are_not_drawn_again(self):
        plan = sample_plan()
        with tempfile.TemporaryDirectory() as tmp:
            done = text_layer.render_frames(plan, render_motion.font_files(plan["fonts"].values()), Path(tmp))
            self.assertEqual(done["rendered"] + done["reused"], round(plan["duration_s"] * plan["fps"]))
            self.assertGreater(done["reused"], 0)
            for t in (plan["text"][0]["end"] - 0.1, plan["counters"][0]["start"] + 1):
                frame = Image.open(Path(tmp) / f"{round(t * plan['fps']) + 1:05d}.png")
                x0, y0, x1, y1 = frame.getchannel("A").getbbox()
                self.assertTrue(0 < x0 < x1 < plan["width"] and 0 < y0 < y1 < plan["height"], (t, x0, y0, x1, y1))


if __name__ == "__main__":
    unittest.main()
