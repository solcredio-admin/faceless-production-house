import json, sys, unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
sys.path.insert(0, str(Path(__file__).resolve().parent / "motion"))
import poses
import scene_design

TALK = "Agy, why do people trust AI agents blindly? Automation bias tricks your brain into relaxing."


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
        self.assertIn("one presenter", brief)

    def talk(self):
        return {"production_id": "P-TALK", "words": [{"w": w, "s": i * 0.4, "e": i * 0.4 + 0.3} for i, w in enumerate(TALK.split())],
            "motion_plan": {
                "topic": "AI Agents and Automation Bias",
                "look": "dialogue",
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

    def test_beats_start_on_their_word_and_bad_ones_are_dropped(self):
        spoken = [("agy", 0.0), ("why", 0.4), ("do", 0.8), ("people", 1.6), ("trust", 2.0), ("agents", 3.2)]
        beats = scene_design.make_beats([
            {"on": "Agy", "shot": "two_shot", "emotion": "curious", "gesture": "wave", "reaction": "nod"},
            {"on": "do", "shot": "insert"},                                       # too soon after the first
            {"on": "People,", "shot": "two_shot", "gesture": "dance"},            # same shot running, unknown gesture
            {"on": "agents", "shot": "drone", "reaction": "recoil"}], "A", spoken, 5.0)
        self.assertEqual([b["t"] for b in beats], [0.0, 1.6, 3.2])
        self.assertEqual((beats[1]["shot"], beats[1]["gesture"]), ("ots_a", "talk"))
        self.assertIn(beats[2]["shot"], scene_design.SHOTS)
        self.assertNotEqual(beats[2]["shot"], beats[1]["shot"])
        self.assertEqual(beats[2]["reaction"], "recoil")
        for raw in (None, [], "x", [{"on": "nowhere"}] * 9):                      # still a cut in every scene long enough for one
            self.assertGreaterEqual(len(scene_design.make_beats(raw, "B", spoken, 5.0)), 2)

    def test_conversation_is_directed_from_the_cli_reply(self):
        from unittest import mock
        part = {"shape": "box", "at": [25, 0, 2], "size": [40, 1, 1], "color": "accent", "motion": "spin", "on": "bias"}
        reply = {"scenes": [{"scene": n, "shows": "x", "floor": True, "mood": "dread", "speaker": "A", "objects": [part],
                             "beats": [{"on": "first", "shot": "low_b", "emotion": "ominous", "gesture": "loom", "reaction": "recoil"}]} for n in (1, 2)]}
        inputs = self.talk()
        ask = mock.Mock(return_value=json.dumps(reply))
        scene_design.design(inputs, ask)
        messages, schema = ask.call_args.args
        self.assertIs(schema, scene_design.DIALOGUE_SCHEMA)
        self.assertIn("[Speaker B: Agy]", messages[1]["content"])
        one, two = inputs["motion_plan"]["scenes"]
        self.assertEqual((one["speaker"], two["speaker"], two["mood"]), ("A", "B", "dread"))   # the voice decides who speaks, not the reply
        made = two["objects"][0]
        self.assertEqual((made["at"][0], made["size"][0], made["motion"]), (3.6, 7.0, "grow"))  # stays in the hologram, appears on its word
        self.assertAlmostEqual(made["delay"], 0.6, places=2)

    def test_without_an_answer_nothing_is_drawn(self):
        with self.assertRaisesRegex(RuntimeError, "limit"):
            def call(*_):
                raise RuntimeError("limit")
            scene_design.design(self.talk(), call)

    def test_every_direction_the_cli_may_give_can_be_drawn(self):
        for gesture in scene_design.GESTURES:
            for pose, size in ((poses.host, 12), (poses.agy, 11)):
                values = [pose(gesture, t / 7) for t in range(60)]
                self.assertTrue(all(len(v) == size and max(map(abs, v)) < 3.2 for v in values), gesture)
                if gesture != "idle":
                    self.assertNotEqual(pose(gesture, 1.0), pose("idle", 1.0), gesture)
        drawn = (Path(__file__).parent / "motion" / "characters.py").read_text()
        for name in scene_design.SHOTS + scene_design.MOODS:
            self.assertIn(f'"{name}": (', drawn)

    def solo(self, look="clay", **board):
        inputs = self.talk()
        inputs["motion_plan"]["look"] = look
        for s in inputs["motion_plan"]["scenes"]:
            del s["speaker"]
        inputs["storyboard"].update(board)
        return inputs

    def test_every_look_has_its_own_presenter_and_world(self):
        drawn = (Path(__file__).parent / "motion" / "casts.py").read_text()
        worlds = set()
        for look in scene_design.WORLDS:
            system, schema, stage = scene_design.direct(self.solo(look))
            self.assertIs(schema, scene_design.CAST_SCHEMA)
            self.assertIn(scene_design.WORLDS[look], system)
            self.assertIn(f'"{look}": {{"world": ', drawn)
            self.assertEqual({d["speaker"] for d in stage}, {None})
            worlds.add(system)
        self.assertEqual(len(worlds), 5)
        self.assertIs(scene_design.direct(self.talk())[1], scene_design.DIALOGUE_SCHEMA)
        for shot in scene_design.CAST_SHOTS:
            self.assertIn(f'"{shot}": ("', drawn)
        for gesture in scene_design.CAST_GESTURES:
            for pose in (poses.host, poses.mirrored(poses.host)):
                self.assertEqual(len(pose(gesture, 1.0)), 12)
                if gesture != "idle":
                    self.assertNotEqual(pose(gesture, 1.0), pose("idle", 1.0), gesture)
        self.assertNotRegex(Path(scene_design.__file__).read_text(), "[\u2014\u2013]")

    def test_the_presenter_acts_on_the_spoken_words(self):
        inputs = self.solo()
        part = {"shape": "box", "at": [0, 0, 2], "size": [2, 1, 1], "color": "accent", "motion": "grow"}
        beats = [{"on": "x", "shot": "wide", "emotion": "excited", "gesture": "present"}, {"on": "tricks", "shot": "two_shot", "emotion": "curious", "gesture": "loom"}]
        reply = {"scenes": [{"scene": n, "objects": [part], "beats": beats} for n in (1, 2)]}
        one, two = scene_design.sanitize(reply, [1, 2], dialogue=scene_design.direct(inputs)[2])
        self.assertNotIn("speaker", one)
        self.assertEqual([(b["shot"], b["gesture"]) for b in two["beats"]], [("wide", "present"), ("medium", "talk")])  # unknown names become known ones
        self.assertNotIn("reaction", two["beats"][0])
        self.assertLess(one["objects"][0]["delay"], 0)                 # the first frame of the video already shows the picture
        self.assertTrue(two["speech"] and all(3.0 <= s < 6.5 for s, _ in two["speech"]))

    def test_a_poor_reply_gets_a_model_and_varied_beats(self):
        for inputs in (self.solo("flat"), self.solo("blocks", chapter={"title": "x"}), self.talk()):
            stage = scene_design.direct(inputs)[2]
            made = scene_design.sanitize({"scenes": [{"scene": 1, "objects": [{"shape": "teapot"}]}]}, [1, 2], dialogue=stage)
            for m in made:
                self.assertGreaterEqual(len(m["objects"]), 3)
                self.assertGreaterEqual(len(m["beats"]), 2)
            self.assertNotEqual([b["shot"] for b in made[0]["beats"]], [b["shot"] for b in made[1]["beats"]])
        for keys, parts in scene_design.STOCK_MODELS:
            for o in parts:
                self.assertIn(o["shape"], scene_design.SHAPES)
                self.assertIn(o["motion"], scene_design.MOTIONS)
        for beats in scene_design.STOCK_BEATS:
            for b in beats:
                self.assertTrue(b["shot"] in scene_design.CAST_SHOTS and b["gesture"] in scene_design.CAST_GESTURES and b["emotion"] in scene_design.EMOTIONS)

    def test_the_picture_always_fills_its_place(self):
        room = (3.0, 2.6, 3.7)
        o = lambda at, size, **k: {"at": at, "to": at, "pivot": at, "size": size, "turn": [0, 0, 0], "motion": "none", "axis": "z", **k}
        for objects in ([o([0, 0, 1], [0.6, 0.6, 0.6])], [o([3, 1, 5], [7, 1, 7]), o([0, 0, 0], [1, 1, 1])],
                        [o([2, 0, 3], [1, 1, 1], motion="spin", pivot=[0, 0, 3])], [o([0, 0, 1], [1, 1, 5], turn=[0, 90, 0])]):
            scale, _, size = poses.fit(objects, room)
            self.assertTrue(all(s <= r + 1e-6 for s, r in zip(size, room)), size)
            self.assertTrue(scale == 1.6 or any(abs(s - r) < 1e-6 for s, r in zip(size, room)), size)
        turned = poses.fit([o([0, 0, 1], [1, 1, 5], turn=[0, 90, 0])], room)[2]
        self.assertGreater(turned[0], turned[2] * 4)

    def test_a_beat_eases_in_from_the_last_one(self):
        beats = [{"t": 0.0, "gesture": "idle"}, {"t": 2.0, "gesture": "throw_hands"}]
        steps = [poses.acting(poses.host, beats, "gesture", 1.9 + i / 30)[6] for i in range(20)]
        self.assertLess(max(abs(a - b) for a, b in zip(steps, steps[1:])), 0.45)


if __name__ == "__main__":
    unittest.main()
