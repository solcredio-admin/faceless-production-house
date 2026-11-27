import unittest
from production import clean_script, script_qa

CFG = {"short": {"min_words": 5, "max_words": 60, "target_words": 20}, "banned_phrases": ["in this video"], "max_script_similarity": 0.45}
SHEET = {"numbers": ["1901", "2"]}

class Clean(unittest.TestCase):
    def test_strips_headings_timestamps_and_preamble(self):
        raw = "Okay, here's a script:\n**(0-5 seconds) Hook:** Ever wondered why?\n**Closing:** That's it."
        self.assertEqual(clean_script(raw), "Ever wondered why? That's it.")

class QA(unittest.TestCase):
    def test_untraceable_number_fails(self):
        ok, checks, stray = script_qa("Found in 1901 by divers, it has 37 gears and still puzzles us.", SHEET, CFG, 0.1)
        self.assertFalse(ok); self.assertFalse(checks["numbers_traceable"]); self.assertEqual(stray, ["37"])

    def test_good_script_passes(self):
        ok, checks, _ = script_qa("Divers found it in 1901. Two thousand years old, it still puzzles everyone.", SHEET, CFG, 0.1)
        self.assertTrue(ok, checks)

    def test_banned_phrase_and_repetition_fail(self):
        self.assertFalse(script_qa("In this video we look at a very old machine.", SHEET, CFG, 0.1)[1]["no_banned_phrases"])
        self.assertFalse(script_qa("A very old machine found by divers long ago.", SHEET, CFG, 0.9)[1]["not_repetitive"])

if __name__ == "__main__":
    unittest.main()
