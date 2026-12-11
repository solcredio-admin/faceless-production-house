import unittest

import subjects


class Pick(unittest.TestCase):
    def test_words_choose_the_set_and_neighbours_differ(self):
        scenes = [{"narration": "The bank lost eight billion dollars."}, {"narration": "Its money vanished."},
                  {"narration": "Nobody noticed."}, {"narration": "A probe left Earth."}]
        got = subjects.for_scenes(scenes)
        self.assertEqual(got[0], "coins")
        self.assertNotEqual(got[1], "coins")
        self.assertIn(got[2], subjects.ABSTRACT)
        self.assertIn(got[3], ("rocket", "globe"))


if __name__ == "__main__":
    unittest.main()
