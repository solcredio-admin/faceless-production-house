import sys, unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
import revise


def board():
    def scene(n, start, **motion):
        return {"scene": n, "start_s": start, "end_s": start + 5, "sfx": [], "vfx": [],
                "motion": {"count_ups": [], "callouts": [], "word_pops": [], **motion}}
    return {"version": 2, "scenes": [scene(1, 0), scene(2, 5, count_ups=[{"at_s": 6.0, "word": "130"}]),
                                     scene(3, 10, callouts=[{"at_s": 11.0, "text": "Third"}])]}


class CueEdits(unittest.TestCase):
    def test_move_goes_to_the_scene_that_holds_the_new_time(self):
        out = revise.apply_cue_edits(board(), [{"op": "move", "cue": "count_up", "to_s": 12.4}])
        self.assertEqual(out["scenes"][1]["motion"]["count_ups"], [])
        self.assertEqual(out["scenes"][2]["motion"]["count_ups"], [{"at_s": 12.4, "word": "130"}])
        self.assertEqual(board()["scenes"][1]["motion"]["count_ups"][0]["at_s"], 6.0)

    def test_remove_by_word_and_refusals(self):
        out = revise.apply_cue_edits(board(), [{"op": "remove", "cue": "callout", "label": "third"}])
        self.assertEqual(out["scenes"][2]["motion"]["callouts"], [])
        for bad in ({"op": "move", "cue": "count_up", "to_s": 99}, {"op": "remove", "cue": "sfx"},
                    {"op": "remove", "cue": "count_up", "at_s": 1.0}):
            with self.assertRaises(revise.Refused):
                revise.apply_cue_edits(board(), [bad])
        with self.assertRaises(revise.Refused):
            revise.apply_cue_edits({"scenes": []}, [{"op": "remove", "cue": "callout"}])

    def test_plan_rules(self):
        self.assertEqual(revise.check_plan({"stages": ["composite", "storyboard"]}), "storyboard")
        for bad in ({"stages": []}, {"stages": ["audio"]}, {"stages": ["motion"]}):
            with self.assertRaises(revise.Refused):
                revise.check_plan(bad)


class Direct(unittest.TestCase):
    def test_cue_sentences_skip_claude_and_others_do_not(self):
        import revise_cli
        self.assertEqual(revise_cli.direct_edit("move the count-up to 12.4s")["cue_edits"],
                         [{"op": "move", "cue": "count_up", "to_s": 12.4}])
        self.assertEqual(revise_cli.direct_edit("Remove the callout 'third'")["cue_edits"][0]["label"], "third")
        self.assertEqual(revise_cli.direct_edit("move the sfx at 3s to 4s")["cue_edits"][0]["at_s"], 3.0)
        self.assertIsNone(revise_cli.direct_edit("make the opening punchier"))
        self.assertIsNone(revise_cli.direct_edit("move the story to the 1900s"))


if __name__ == "__main__":
    unittest.main()
