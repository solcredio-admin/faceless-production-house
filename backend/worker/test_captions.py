import unittest

import captions


class Rules(unittest.TestCase):
    def test_no_rules_changes_nothing(self):
        r = captions.rules({})
        self.assertEqual(captions.apply("anything here", ["a"], ["#x"], r), (["a"], ["#x"]))
        self.assertEqual(captions.style_hint(r), "")

    def test_keywords_are_repeated_phrases_not_filler(self):
        text = "Cash flow matters. Cash flow beats profit. Profit is an opinion, cash flow is a fact, and it was really going well."
        self.assertEqual(captions.keyword_phrases(text, 2)[0], "cash flow")
        self.assertNotIn("really", " ".join(captions.keyword_phrases(text, 5)))

    def test_hashtags_off_and_keywords_line(self):
        r = captions.check({"keywords": 2, "hashtags": False, "samples": ["  Cash flow  explained "]})
        lines, tags = captions.apply("Cash flow matters. Cash flow beats profit.", ["intro"], ["#x"], r)
        self.assertEqual(tags, [])
        self.assertTrue(lines[-1].startswith("Keywords: cash flow"))
        self.assertIn("- Cash flow explained", captions.style_hint(r))

    def test_bad_rules_are_refused(self):
        for bad in ({"keywords": 99}, {"keywords": "3"}, {"hashtags": "yes"}, {"samples": ["x"] * 11}, {"samples": [3]}):
            with self.assertRaises(ValueError):
                captions.check(bad)


if __name__ == "__main__":
    unittest.main()
