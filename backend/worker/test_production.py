import unittest
from production import clean_script, generation_targets, script_qa, specificity

CFG = {"short": {"min_words": 5, "max_words": 60, "target_words": 20}, "banned_phrases": ["in this video"], "max_script_similarity": 0.45}
SHEET = {"numbers": ["1901", "2"]}

class Clean(unittest.TestCase):
    def test_strips_headings_timestamps_and_preamble(self):
        raw = "Okay, here's a script:\n**(0-5 seconds) Hook:** Ever wondered why?\n**Closing:** That's it."
        self.assertEqual(clean_script(raw), "Ever wondered why? That's it.")

    def test_no_em_or_en_dashes(self):
        self.assertEqual(clean_script("It was fast\u2014really fast \u2013 and cheap."), "It was fast, really fast, and cheap.")


class QA(unittest.TestCase):
    def test_untraceable_number_fails(self):
        ok, checks, stray = script_qa("Found in 1901 by divers, it has 37 gears and still puzzles us.", SHEET, CFG, 0.1)
        self.assertFalse(ok); self.assertFalse(checks["numbers_traceable"]); self.assertEqual(stray, ["37"])

    def test_good_script_passes(self):
        ok, checks, _ = script_qa("Divers found it in 1901. Two thousand years old, it still puzzles everyone.", SHEET, CFG, 0.1)
        self.assertTrue(ok, checks)

    def test_meta_narration_fails(self):
        self.assertFalse(script_qa("You'd learn how feedback loops work in 1901.", SHEET, CFG, 0.1)[1]["no_meta_narration"])
        self.assertTrue(script_qa("Feedback loops ran water clocks in 1901.", SHEET, CFG, 0.1)[1]["no_meta_narration"])

    def test_banned_phrase_and_repetition_fail(self):
        self.assertFalse(script_qa("In this video we look at a very old machine.", SHEET, CFG, 0.1)[1]["no_banned_phrases"])
        self.assertFalse(script_qa("A very old machine found by divers long ago.", SHEET, CFG, 0.9)[1]["not_repetitive"])

class Specificity(unittest.TestCase):
    def test_counts_names_and_numbers_not_sentence_starts(self):
        self.assertEqual(specificity("The ship sank in 1912. It carried Astor and Guggenheim."), 30.0)

    def test_channel_profile_applies(self):
        prof = {"min_words": 5, "max_words": 60, "max_hook_words": 3, "min_specificity": 50}
        ok, checks, _ = script_qa("Divers found it in 1901. Two thousand years old, it still puzzles everyone.", SHEET, CFG, 0.1, prof)
        self.assertFalse(checks["short_hook"]); self.assertFalse(checks["specific"])

    def test_learned_profile_sets_generation_targets(self):
        profile, target = generation_targets(CFG, {
            "min_words": 10, "max_words": 15, "max_hook_words": 8, "min_specificity": 4,
        })
        self.assertEqual(target, 15)
        self.assertEqual(profile["max_hook_words"], 8)
        self.assertEqual(profile["min_specificity"], 4)


if __name__ == "__main__":
    unittest.main()
