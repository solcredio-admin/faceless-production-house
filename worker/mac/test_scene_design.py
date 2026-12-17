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

    def test_brief_includes_on_screen_beats_for_each_scene(self):
        inputs = {
            "motion_plan": {
                "topic": "Voyager 1",
                "look": "3d",
                "palette": {"bg": "#0b1020", "accent": "#f59e0b", "secondary": "#38bdf8", "text": "#ffffff"},
                "scenes": [{"scene": 1, "start": 0.0, "end": 4.0}],
                "counters": [{"start": 1.2, "value": 24, "prefix": "", "suffix": "h"}],
                "callouts": [{"start": 2.5, "text": "VOYAGER"}],
            },
            "storyboard": {"scenes": [{"scene": 1, "narration": "Signals take 24 hours from Voyager."}]},
        }
        brief = scene_design.build_brief(inputs)
        self.assertIn("counter 24h", brief)
        self.assertIn("callout 'VOYAGER'", brief)
        self.assertIn("talking-head dialogue stage", brief)

    def test_sanitize_clamps_dialogue_direction_fields(self):
        reply = {"setting": "cozy_room", "scenes": [
            {"scene": 1, "speaker": "A", "shot": "ots_a", "emotion": "curious",
             "objects": [{"shape": "box", "at": [0, 0, 2], "size": [1, 1, 1], "color": "accent"}]},
            {"scene": 2, "speaker": "bogus", "shot": "invalid", "emotion": "weird",
             "objects": [{"shape": "sphere", "at": [0, 0, 2], "size": [1, 1, 1], "color": "secondary"}]},
        ]}
        got = scene_design.sanitize(reply, [1, 2], dialogue=True)
        self.assertEqual((got[0]["speaker"], got[0]["shot"], got[0]["emotion"]), ("A", "ots_a", "curious"))
        self.assertEqual((got[1]["speaker"], got[1]["shot"], got[1]["emotion"]), ("B", "ots_b", "explaining"))

    def test_locked_speakers_and_agy_brief(self):
        reply = {"setting": "clean_studio", "scenes": [
            {"scene": 1, "speaker": "B", "shot": "ots_b", "emotion": "curious",
             "objects": [{"shape": "box", "at": [0, 0, 2], "size": [1, 1, 1], "color": "accent"}]},
            {"scene": 2, "speaker": "A", "shot": "ots_a", "emotion": "explaining",
             "objects": [{"shape": "sphere", "at": [0, 0, 2], "size": [1, 1, 1], "color": "secondary"}]},
        ]}
        got = scene_design.sanitize(reply, [1, 2], dialogue=True, locked_speakers={1: "A", 2: "B"})
        self.assertEqual([g["speaker"] for g in got], ["A", "B"])

        inputs = {
            "motion_plan": {
                "topic": "AI Agents and Automation Bias",
                "look": "dialogue",
                "setting": "cozy_room",
                "partner_name": "Agy",
                "palette": {"bg": "#111427", "accent": "#3186ff", "secondary": "#00b95c", "text": "#f8fafc"},
                "scenes": [
                    {"scene": 1, "start": 0.0, "end": 3.0, "speaker": "A", "speaker_name": "Host"},
                    {"scene": 2, "start": 3.0, "end": 6.5, "speaker": "B", "speaker_name": "Agy"},
                ],
                "counters": [], "callouts": [],
            },
            "storyboard": {"scenes": [
                {"scene": 1, "narration": "Agy, why do people trust AI agents blindly?"},
                {"scene": 2, "narration": "Automation bias tricks your brain into relaxing."},
            ]},
        }
        brief = scene_design.build_brief(inputs)
        self.assertIn("[Speaker A: Host]", brief)
        self.assertIn("[Speaker B: Agy]", brief)
        self.assertIn("LOCKED to 'cozy_room'", brief)

    def test_deterministic_fallback_when_both_clis_exhausted(self):
        from unittest import mock
        inputs = {
            "production_id": "P-2026-12-0099",
            "motion_plan": {
                "topic": "Why Voyager 1 Still Sends Signals",
                "look": "3d",
                "palette": {"bg": "#0b1020", "accent": "#f59e0b", "secondary": "#38bdf8", "text": "#ffffff"},
                "scenes": [
                    {"scene": 1, "start": 0.0, "end": 4.0},
                    {"scene": 2, "start": 4.0, "end": 8.0},
                ],
                "counters": [], "callouts": [],
            },
            "storyboard": {"scenes": [
                {"scene": 1, "narration": "In 1977 NASA launched Voyager 1 into space."},
                {"scene": 2, "narration": "It is now 100 times farther than Mars."},
            ]},
        }
        with mock.patch("scene_design.claude_cli.complete", side_effect=RuntimeError("claude: limit ; agy: quota exhausted")):
            usage = scene_design.design(inputs)
        self.assertEqual(usage["provider"], "deterministic-fallback")
        self.assertEqual(inputs["motion_plan"]["setting"], "cozy_room")
        for sc in inputs["motion_plan"]["scenes"]:
            self.assertGreaterEqual(len(sc["objects"]), 4)
            self.assertIn(sc["speaker"], ("A", "B"))
            self.assertIn(sc["camera"], scene_design.CAMERAS)


if __name__ == "__main__":
    unittest.main()
