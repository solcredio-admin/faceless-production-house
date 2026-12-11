import unittest

import subjects


class Pick(unittest.TestCase):
    def test_scene_words_choose_the_set_and_neighbours_differ(self):
        scenes = [{"narration": "The bank lost eight billion dollars."}, {"narration": "Its money vanished."},
                  {"narration": "A probe left Earth."}]
        got = subjects.for_scenes(scenes)
        self.assertEqual(got[0], "coins")
        self.assertNotEqual(got[1], "coins")
        self.assertIn(got[2], ("rocket", "globe"))

    def test_topic_keeps_scenes_with_no_keyword_on_theme(self):
        scenes = [{"narration": "Nobody noticed."}, {"narration": "It was quiet."}]
        got = subjects.for_scenes(scenes, "How a hospital hid a deadly virus")
        self.assertEqual(got[0], "heart")
        self.assertIn(got[1], ("shield", "heart", "city", "bulb", "people", "orbit", "blocks", "tunnel"))

    def test_nothing_matches_is_abstract(self):
        self.assertIn(subjects.for_scenes([{"narration": "Hmm."}])[0], subjects.ABSTRACT)

    def test_theme_follows_the_topic(self):
        scenes = [{"narration": "A bank lost money."}, {"narration": "Nobody noticed."}]
        self.assertEqual(subjects.theme(scenes, "Where did the money go"), "coins")
        self.assertIsNone(subjects.theme([{"narration": "Hmm."}], ""))

    def test_every_set_has_words_and_a_builder(self):
        for name in subjects.WORDS:
            self.assertTrue(subjects.VOCAB[name])


if __name__ == "__main__":
    unittest.main()
