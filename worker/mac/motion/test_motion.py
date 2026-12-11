import json
import os
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import render_motion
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


if __name__ == "__main__":
    unittest.main()
