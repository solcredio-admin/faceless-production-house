import unittest

from render import scene_times, parse_qa, judge, ass_subtitles, no_dashes

CFG = {"width": 1080, "height": 1920, "fps": 30, "subtitle_margin_v": 420,
       "qa": {"lufs_min": -16.5, "lufs_max": -11.5, "true_peak_max": -1.0, "max_black_s": 0.5, "max_freeze_s": 4.0,
              "duration_tolerance_s": 1.0, "max_mb": 60}}
PROBE = {"streams": [{"codec_type": "video", "width": 1080, "height": 1920, "r_frame_rate": "30/1"}, {"codec_type": "audio"}],
         "format": {"duration": "58.9", "size": "21000000"}}
EBUR = "Summary:\n  Integrated loudness:\n    I:         -14.1 LUFS\n  True peak:\n    Peak:       -1.6 dBFS"


class SceneTimes(unittest.TestCase):
    def test_scenes_follow_word_timings(self):
        scenes = [{"narration": "one two"}, {"narration": "three four five"}]
        words = [{"s": 0.1}, {"s": 0.5}, {"s": 1.2}, {"s": 1.6}, {"s": 2.0}]
        self.assertEqual(scene_times(scenes, words, 2.5), [(0.0, 1.2), (1.2, 2.9)])


class MediaQA(unittest.TestCase):
    def test_good_render_passes(self):
        m = parse_qa(PROBE, EBUR, "", "")
        ok, checks = judge(m, CFG, 58.7, True)
        self.assertTrue(ok, checks)
        self.assertEqual((m["lufs"], m["true_peak_db"], m["fps"]), (-14.1, -1.6, 30.0))

    def test_black_frozen_loud_and_missing_audio_fail(self):
        probe = {**PROBE, "streams": PROBE["streams"][:1]}
        m = parse_qa(probe, EBUR.replace("-14.1", "-9.0"), "black_start:3 black_end:4.2 black_duration:1.2",
                     "lavfi.freezedetect.freeze_duration: 6.5")
        ok, checks = judge(m, CFG, 58.7, True)
        self.assertFalse(ok)
        for k in ("audio_present", "loudness", "no_black_frames", "no_frozen_frames"):
            self.assertFalse(checks[k], k)

    def test_non_square_pixels_fail_aspect(self):
        probe = {**PROBE, "streams": [{**PROBE["streams"][0], "sample_aspect_ratio": "16:9"}, PROBE["streams"][1]]}
        self.assertFalse(judge(parse_qa(probe, EBUR, "", ""), CFG, 58.7, True)[1]["aspect_9_16"])

    def test_wrong_duration_fails(self):
        self.assertFalse(judge(parse_qa(PROBE, EBUR, "", ""), CFG, 50.0, True)[1]["duration"])


class Karaoke(unittest.TestCase):
    def test_word_durations_include_pauses(self):
        ass = ass_subtitles([[("Hi", 1.0, 1.2), ("there.", 1.5, 1.9)]], {"accent": "#38bdf8"}, CFG)
        self.assertIn("{\\kf50}Hi {\\kf40}there.", ass)        # 1.0->1.5 and 1.5->1.9
        self.assertIn("&H00F8BD38", ass)                      # accent converted to BGR
        self.assertIn("Dialogue: 1,0:00:01.00,0:00:01.90,Sub", ass)
        self.assertIn("Dialogue: 0,0:00:01.00,0:00:01.90,Box", ass)   # one background box per line

    def test_lines_never_overlap_or_move(self):  # overlap made libass push the text out of its box
        ass = ass_subtitles([[("Hi.", 1.0, 1.2)], [("Bye.", 1.5, 2.0)]], {"accent": "#38bdf8"}, CFG)
        self.assertIn("Dialogue: 1,0:00:01.00,0:00:01.50,Sub", ass)  # 0.8 s minimum yields to the next line
        self.assertIn("{\\pos(540,1500)}", ass)


class Titles(unittest.TestCase):
    def test_no_em_or_en_dashes(self):
        self.assertEqual(no_dashes("Voyager 1 \u2014 still talking"), "Voyager 1, still talking")
        self.assertEqual(no_dashes("Light\u2014slow \u2013 really"), "Light, slow, really")
        self.assertEqual(no_dashes("The Russo\u2013Japanese War \u2014"), "The Russo-Japanese War")


if __name__ == "__main__":
    unittest.main()
