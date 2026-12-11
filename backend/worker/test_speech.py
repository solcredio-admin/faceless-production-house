import unittest
from speech import align, cues, ts, hold, match_ratio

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

    def test_trailing_words_clamped_to_audio(self):
        out = align(["a", "b", "c", "d"], [("a", 0.0, 0.4)], audio_end=0.6)
        self.assertTrue(all(e <= 0.6 + 1e-9 for _, _, e in out))

    def test_dashes_and_curly_apostrophes_match(self):
        out = align(["Moon\u2019s", "eclipses\u2014long", "hand-powered."],
                    [("moon's", 0.0, 0.3), ("eclipses", 0.4, 0.8), ("long", 0.9, 1.1), ("hand", 1.2, 1.4), ("-powered", 1.4, 1.8)])
        self.assertEqual([w for w, _, _ in out], ["Moon\u2019s", "eclipses\u2014long", "hand-powered."])
        self.assertEqual(out[1][1:], (0.4, 1.1)); self.assertEqual(out[2][1:], (1.2, 1.8))
        self.assertEqual(match_ratio(["Moon\u2019s", "eclipses\u2014long"], [("moon's", 0, 1), ("eclipses", 1, 2), ("long", 2, 3)]), 1.0)

    def test_match_ratio(self):
        self.assertEqual(match_ratio(["Hello", "big", "world."], [("hello", 0, 1), ("world", 1, 2)]), 0.667)


class Cues(unittest.TestCase):
    def test_hold_extends_until_next_cue(self):
        self.assertEqual(hold([("Hi.", 0.0, 0.1), ("There.", 2.0, 2.4)], 3.0),
                         [("Hi.", 0.0, 0.8), ("There.", 2.0, 2.8)])

    def test_lines_respect_limits_and_sentence_breaks(self):
        words = [(w, i * 0.3, i * 0.3 + 0.25) for i, w in enumerate("This is a fairly long sentence that should be split. Next one.".split())]
        cs = cues(words)
        self.assertTrue(all(len(t) <= 42 for t, _, _ in cs))
        self.assertTrue(cs[-1][0] == "Next one.")

    def test_timestamp_format(self):
        self.assertEqual(ts(3661.5, ","), "01:01:01,500")

if __name__ == "__main__":
    unittest.main()


class JoinNumbers(unittest.TestCase):
    def test_whisper_split_figures_match_the_script_again(self):
        from speech import join_numbers
        asr = [(w, i, i + 1) for i, w in enumerate(["Ash", "fell", "1", ",000", "km,", "50", "%", "in", "1", ",471."])]
        joined = join_numbers(asr)
        self.assertEqual([w for w, _, _ in joined], ["Ash", "fell", "1,000", "km,", "50%", "in", "1,471."])
        self.assertEqual(joined[2][1:], (2, 4))  # the joined figure keeps both timings
        self.assertEqual(match_ratio(["Ash", "fell", "1,000", "km,", "50%", "in", "1471."], joined), 1.0)
