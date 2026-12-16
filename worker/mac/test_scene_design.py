import sys, unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
import scene_design


class Sanitize(unittest.TestCase):
    def test_bounds_bad_values_and_expands_copies(self):
        reply = {"scenes": [{"scene": 1, "objects": [
            {"shape": "box", "at": [999, 0, "x"], "size": [1, -5, 1], "color": "import os", "motion": "explode", "copies": 3, "step": [1, 0, 0]},
            {"shape": "teapot"}]}]}
        got = scene_design.sanitize(reply, [1])[0]["objects"]
        self.assertEqual(len(got), 3)
        self.assertEqual((got[0]["at"], got[0]["size"][1], got[0]["color"], got[0]["motion"]), ([30, 0, 0], 0.03, "accent", "none"))
        self.assertEqual(got[2]["at"][0], 32)

    def test_a_scene_with_nothing_is_an_error(self):
        with self.assertRaises(RuntimeError):
            scene_design.sanitize({"scenes": []}, [1])


if __name__ == "__main__":
    unittest.main()
