import json, unittest
from unittest import mock

import edit_decisions as ed
import style_registry
from animate import build
from motion_plan import build_plan

TEXT = "FTX was worth billions. It ranked third by volume. Over 130 firms followed John J. Ray in."
WORDS = [{"w": w, "s": i * 0.5, "e": i * 0.5 + 0.4} for i, w in enumerate(TEXT.split())]
AUDIO = len(WORDS) * 0.5
STYLE = style_registry.load("vox-explainer")
N = len(WORDS)


def scene(a, b, **over):
    return {"first_word": a, "last_word": b, "visual": "stock", "footage_queries": ["trading screens"], "asset_id": "",
            "transition": "cut", "word_pops": [], "count_ups": [], "callouts": [], "sfx": [], "vfx": [], **over}


def reply(*scenes):
    return {"music_mood": "tense", "scenes": list(scenes) or [
        scene(0, 3), scene(4, 8, callouts=[{"word": 6, "text": "third"}]), scene(9, N - 1, visual="branded", count_ups=[10])]}


class Check(unittest.TestCase):
    def check(self, r):
        ed.check(r, WORDS, STYLE, set(), AUDIO)

    def test_good_reply_passes_and_initials_do_not_end_a_sentence(self):
        self.check(reply())
        self.assertEqual(ed.sentence_ends(WORDS), {3, 8, N - 1})

    def test_rejections(self):
        for bad in (reply(scene(0, 8), scene(9, N - 1)),                            # one scene over two sentences
                    reply(scene(0, 3), scene(4, 8)),                                # last sentence missing
                    reply(scene(0, 3, transition="zoom"), scene(4, 8), scene(9, N - 1)),
                    reply(scene(0, 3, callouts=[{"word": 1, "text": "fraud"}]), scene(4, 8), scene(9, N - 1)),
                    reply(scene(0, 3, count_ups=[1]), scene(4, 8), scene(9, N - 1)),
                    reply(scene(0, 3, visual="asset", asset_id="9"), scene(4, 8), scene(9, N - 1)),
                    {**reply(), "music_mood": "jazzy"}):
            with self.assertRaises(ValueError):
                self.check(bad)

    def test_board_keeps_every_word_and_both_renderers_use_the_cues(self):
        board = ed.to_board(reply(), WORDS, AUDIO)
        self.assertEqual(" ".join(s["narration"] for s in board["scenes"]), TEXT)
        plan = build_plan("vox-explainer", board, WORDS, AUDIO)
        self.assertEqual([c["text"] for c in plan["callouts"]], ["THIRD"])
        self.assertEqual(plan["counters"][0]["value"], 130)
        events = build([(w["w"], w["s"], w["e"]) for w in WORDS], board["scenes"],
                       [(s["start_s"], s["end_s"]) for s in board["scenes"]], {"accent": "#ffffff"}, "pop")
        self.assertIn("Counter", {e[0] for e in events})


class Retry(unittest.TestCase):
    def run_with(self, *replies):
        with mock.patch.object(ed.llm, "complete", side_effect=[(r, {}) for r in replies]) as call:
            return ed.decide(None, WORDS, "vox-explainer", {}, AUDIO), call

    def test_two_retries_then_success(self):
        board, call = self.run_with("not json", json.dumps(reply(scene(0, 8))), json.dumps(reply()))
        self.assertEqual((board["attempts"], call.call_count), (3, 3))

    def test_third_failure_gives_up(self):
        with self.assertRaises(RuntimeError):
            self.run_with("x", "x", "x", json.dumps(reply()))

    def test_api_schema_drops_unsupported_keywords(self):
        self.assertNotIn("minimum", json.dumps(ed.api_schema(ed.schema())))


if __name__ == "__main__":
    unittest.main()
