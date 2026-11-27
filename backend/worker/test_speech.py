import unittest
from speech import align, cues, ts

class Align(unittest.TestCase):
    def test_exact_match_uses_asr_times(self):
        out = align(["Hello", "world."], [("hello", 0.0, 0.5), ("world", 0.6, 1.0)])
        self.assertEqual(out, [("Hello", 0.0, 0.5), ("world.", 0.6, 1.0)])

    def test_missing_word_is_interpolated_between_neighbours(self):
        out = align(["The", "Antikythera", "mechanism"], [("the", 0.0, 0.2), ("anti", 0.3, 0.6), ("mechanism", 1.0, 1.5)])
        self.assertEqual(out[0][1:], (0.0, 0.2)); self.assertEqual(out[2][1:], (1.0, 1.5))
        self.assertTrue(0.2 <= out[1][1] < out[1][2] <= 1.0)

    def test_trailing_unmatched_words_extend_after_last(self):
        out = align(["one", "two", "three"], [("one", 0.0, 0.4)])
        self.assertTrue(out[1][1] >= 0.4 and out[2][1] > out[1][1])

class Cues(unittest.TestCase):
    def test_lines_respect_limits_and_sentence_breaks(self):
        words = [(w, i * 0.3, i * 0.3 + 0.25) for i, w in enumerate("This is a fairly long sentence that should be split. Next one.".split())]
        cs = cues(words)
        self.assertTrue(all(len(t) <= 42 for t, _, _ in cs))
        self.assertTrue(cs[-1][0] == "Next one.")

    def test_timestamp_format(self):
        self.assertEqual(ts(3661.5, ","), "01:01:01,500")

if __name__ == "__main__":
    unittest.main()
