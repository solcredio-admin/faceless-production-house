import unittest
from speech import align, cues, even_out, ts, hold, match_ratio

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
        self.assertEqual(match_ratio(["Hello", "big", "world."], [("hello", 0, 1), ("world", 1, 2)]), 0.769)

    def test_whisper_word_splits_are_not_missing_narration(self):
        script = ["OpenAI's", "A.I.", "on", "Character.AI", "rethought", "it."]
        asr = [(w, i, i + 1) for i, w in enumerate(["open", "AI's", "AI", "on", "character", "AI", "re", "thought", "it"])]
        self.assertEqual(match_ratio(script, asr), 1.0)


class Cues(unittest.TestCase):
    def test_even_out_spreads_a_skipped_phrase(self):
        # P-2026-12-1485: Whisper missed "Allegedly, by pinning the blame on a colleague."
        cs = [("So how did he think he'd get away with", 27.0, 29.98), ("it?", 29.98, 29.98),
              ("Allegedly, by pinning the blame on a", 29.98, 30.12), ("colleague.", 30.12, 30.14),
              ("That colleague later got an alert from", 30.14, 32.4), ("Apple, saying his own phone had been", 32.4, 34.6)]
        out = even_out(cs)
        self.assertTrue(all(len(t) / (e - s) <= 22 for t, s, e in out))
        self.assertEqual([t for t, _, _ in out], [t for t, _, _ in cs])
        self.assertEqual((out[0][1], out[-1][2]), (27.0, 34.6))            # the window's edges stay put
        self.assertTrue(all(out[k][2] == out[k + 1][1] for k in range(len(out) - 1)))
        ok = [("Fine.", 0.0, 1.0), ("Also fine.", 1.0, 2.0)]
        self.assertEqual(even_out(ok), ok)
        fast = [("x" * 40, 0.0, 0.5), ("y" * 40, 0.5, 1.0)]               # truly too fast: still too fast
        self.assertTrue(len(even_out(fast)[0][0]) / (even_out(fast)[0][2] - even_out(fast)[0][1]) > 22)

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


class SlowerVoice(unittest.TestCase):
    def test_slows_just_enough_and_always_ends(self):
        from speech import MAX_CPS, MIN_SPEED, slower
        self.assertEqual(slower(0.95, 24.0), 0.85)
        self.assertEqual(slower(1.0, 60.0), MIN_SPEED)
        self.assertIsNone(slower(MIN_SPEED, 25.0))
        speed, steps = 1.08, 0
        while speed is not None:   # even if slowing never helps, it reaches the floor
            speed, steps = slower(speed, MAX_CPS + 0.01), steps + 1
        self.assertLess(steps, 25)


class JoinNumbers(unittest.TestCase):
    def test_whisper_split_figures_match_the_script_again(self):
        from speech import join_numbers
        asr = [(w, i, i + 1) for i, w in enumerate(["Ash", "fell", "1", ",000", "km,", "50", "%", "in", "1", ",471."])]
        joined = join_numbers(asr)
        self.assertEqual([w for w, _, _ in joined], ["Ash", "fell", "1,000", "km,", "50%", "in", "1,471."])
        self.assertEqual(joined[2][1:], (2, 4))  # the joined figure keeps both timings
        self.assertEqual(match_ratio(["Ash", "fell", "1,000", "km,", "50%", "in", "1471."], joined), 1.0)


class SpokenNormalization(unittest.TestCase):
    def test_splits_sentences_without_breaking_initials_or_titles(self):
        from speech import split_sentences
        text = "The new CEO is John J. Ray III. Dr. Price scanned it in the U.S. lab. Then it worked."
        self.assertEqual(split_sentences(text), [
            "The new CEO is John J. Ray III.",
            "Dr. Price scanned it in the U.S. lab.",
            "Then it worked.",
        ])

    def test_spoken_text_expands_units_and_keeps_alignment_and_ratio(self):
        from speech import spoken_text
        self.assertEqual(spoken_text("Voyager drifts 173.02 AU away at 17 km/s."),
                         "Voyager drifts 173.02 astronomical units away at 17 kilometers per second.")
        self.assertEqual(spoken_text("Built in the 2nd century BC with US$10 billion and 45 km."),
                         "Built in the 2nd century B C with 10 billion US dollars and 45 kilometers.")
        # Display script keeps "173.02 AU", Whisper hears "173.02 astronomical units"
        script_words = ["Voyager", "drifts", "173.02", "AU", "away."]
        asr = [("voyager", 0.0, 0.3), ("drifts", 0.3, 0.6), ("173.02", 0.6, 1.0),
               ("astronomical", 1.0, 1.4), ("units", 1.4, 1.7), ("away", 1.7, 2.0)]
        out = align(script_words, asr)
        self.assertEqual([w for w, _, _ in out], script_words)
        self.assertEqual(out[3][1:], (1.0, 1.7))
        self.assertEqual(match_ratio(script_words, asr), 1.0)


class DualVoiceDialogue(unittest.TestCase):
    def test_tts_segments_routes_host_and_agy_voices_with_turn_pauses(self):
        from speech import tts_segments
        turns = [
            {"speaker": "A", "name": "Host", "text": "Agy, is this new AI agent safe?"},
            {"speaker": "B", "name": "Agy", "text": "It clicks fast. Your brain stops checking."},
        ]
        vp = {"voice": "am_michael", "partner_voice": "bf_emma"}
        segs = tts_segments("unused", turns, vp)
        self.assertEqual(segs, [
            ("Agy, is this new AI agent safe?", "am_michael", 0.18),
            ("It clicks fast.", "bf_emma", 0.12),
            ("Your brain stops checking.", "bf_emma", 0.18),
        ])


if __name__ == "__main__":
    unittest.main()
