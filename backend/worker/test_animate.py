import unittest
from animate import hook_events, number_value, counter_events, build, wrap_lines

BRAND = {"accent": "#facc15", "text": "#ffffff"}


class Hook(unittest.TestCase):
    def test_text_grows_exactly_as_spoken(self):
        ev = hook_events([("Why", 0.0, 0.2), ("did", 0.3, 0.4), ("FTX", 0.5, 0.8), ("fall?", 0.9, 1.2)], 3.0, "#fff", "pop")
        self.assertEqual([round(e[1], 1) for e in ev], [0.0, 0.3, 0.5, 0.9])     # each word appears when spoken
        self.assertEqual(ev[-1][2], 3.0)                                          # last state holds to scene end
        self.assertTrue(ev[-1][3].endswith("FALL?"))
        self.assertIn("\\N", ev[-1][3])                                           # wrapped by width

    def test_no_line_wider_than_the_frame(self):
        words = "HOW DID A SINGLE EXPLOIT SPREAD TO OVER 300,000 COMPUTERS".split()
        lines = wrap_lines(words)
        for n in set(lines):
            self.assertLessEqual(len(" ".join(w for w, l in zip(words, lines) if l == n)), 14)
        ev = hook_events([("Electroencephalography", 0, 1)], 2, "#fff", "pop")
        self.assertIn("\\fscx63", ev[0][3])   # a too-long single word is squeezed to fit


class Numbers(unittest.TestCase):
    def test_counts_quantities_not_years(self):
        self.assertEqual(number_value("37"), (37.0, "", False))
        self.assertEqual(number_value("$4,500"), (4500.0, "", True))
        self.assertEqual(number_value("80%"), (80.0, "%", False))
        self.assertIsNone(number_value("1637"))   # a year: shown as spoken, never counted
        self.assertIsNone(number_value("1"))
        self.assertIsNone(number_value("word"))

    def test_counter_ends_on_exact_value(self):
        ev = counter_events(37.0, "", False, 5.0)
        self.assertEqual(ev[0][3], "0"); self.assertEqual(ev[-1][3], "37")
        self.assertAlmostEqual(ev[-1][2], 5.0 + 0.7 + 1.4)


class Build(unittest.TestCase):
    def test_hook_then_callout_and_counter_without_overlap(self):
        words = [("Why", 0, .2), ("tulips?", .3, .8), ("Dutch", 2, 2.3), ("traders", 2.4, 2.8), ("paid", 3, 3.2), ("37", 3.3, 3.6),
                 ("times", 3.7, 4), ("more.", 4.1, 4.5)]
        scenes = [{"scene": 1, "narration": "Why tulips?"},
                  {"scene": 2, "narration": "Dutch traders paid 37 times more.", "highlight_words": ["Dutch"]}]
        ev = build(words, scenes, [(0, 2), (2, 5)], BRAND, "pop")
        styles = [e[0] for e in ev]
        self.assertEqual(styles[:2], ["Hook", "Hook"])
        self.assertLessEqual(max(e[2] for e in ev if e[0] == "Hook"), 0.8 + 0.8)  # hook clears 0.8 s after it's spoken
        self.assertIn("Callout", styles)
        self.assertNotIn("Counter", styles)  # 37 comes 1.3 s after the callout: one graphic at a time

    def test_vox_ass_includes_editorial_card_and_presenter_timeline(self):
        from animate import ass
        import presenter
        ev = [("Callout", 1.0, 2.5, "NASA"), ("Counter", 3.0, 4.0, "47%")]
        out = ass(ev, BRAND, 1080, 1920)
        self.assertIn("Style: VoxCard,", out)
        self.assertIn("Dialogue: 0,", out)
        self.assertIsNotNone(presenter.sprite_dir("CH01"))
        self.assertIsNotNone(presenter.sprite_dir("CH99"))  # falls back to CH03
        tl = presenter.timeline([{"s": 0.2, "e": 0.9}], 4.0)
        states = {s for s, _ in tl}
        self.assertIn("talk_mid", states)
        self.assertIn("blink", states)
        self.assertIn("idle", states)


if __name__ == "__main__":
    unittest.main()
