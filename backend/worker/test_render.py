import json
import unittest
from contextlib import nullcontext
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

import render
from render import scene_times, parse_qa, judge, ass_subtitles, pick_clip, relevance, scene_clip, no_dashes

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


class Stock(unittest.TestCase):
    def hit(self, i, w, h, dur=10):
        return {"id": i, "duration": dur, "videos": {"medium": {"url": "u", "width": w, "height": h}}}

    def test_pixabay_key_is_required(self):
        with mock.patch.dict(render.os.environ, {}, clear=True):
            with self.assertRaisesRegex(RuntimeError, "PIXABAY_API_KEY"):
                render.stock_clip(None, "P-2026-0001", {"scene": 1}, set(), 5)

    def test_prefers_tall_unused_long_enough(self):
        hits = [self.hit(1, 1920, 1080), self.hit(2, 1080, 1920), self.hit(3, 1080, 1920, dur=1), self.hit(4, 720, 1280)]
        self.assertEqual(pick_clip(hits, set(), 5)["id"], 2)
        self.assertEqual(pick_clip(hits, {2}, 5)["id"], 4)
        self.assertIsNone(pick_clip([self.hit(1, 1920, 1080, dur=1)], set(), 5))

    def test_wrong_footage_is_refused(self):
        waterfall = {**self.hit(1, 1080, 1920), "tags": "waterfall, river, autumn"}
        engine = {**self.hit(2, 1920, 1080), "tags": "steam engine, locomotive, machine"}
        self.assertEqual(pick_clip([waterfall, engine], set(), 5, "old steam engine")["id"], 2)
        self.assertIsNone(pick_clip([waterfall], set(), 5, "ancient Egyptian water clock"))
        self.assertEqual(relevance("steam engines", "steam engine, train"), 1.0)
        self.assertEqual(relevance("kill switch stopped", "flower, stop, nature"), 0.0)   # loose prefixes don't count

    def test_stock_clip_falls_back_to_scene_noun(self):
        queries = []
        police = {**self.hit(5, 1080, 1920), "tags": "police officers"}
        police["videos"]["medium"]["url"] = "https://example.test/police.mp4"

        def search(_connection, _key, query, _category):
            queries.append(query)
            return {"hits": [police] if query == "police" else []}

        connection = mock.Mock()
        connection.execute.return_value.fetchone.return_value = (1,)
        with (
            mock.patch.dict(render.os.environ, {"PIXABAY_API_KEY": "test-key"}),
            mock.patch.object(render, "pixabay_search", side_effect=search),
            mock.patch.object(render, "save_artifact", return_value=(Path("/tmp/police.mp4"), {})),
            mock.patch("urllib.request.urlopen") as download,
        ):
            download.return_value.read.return_value = b"police clip"
            path = render.stock_clip(
                connection, "P-2026-0001",
                {"scene": 1, "asset_query": "Police officers reviewing maps", "keyword_query": "Police officers"},
                set(), 5,
            )

        self.assertEqual(path, Path("/tmp/police.mp4"))
        self.assertEqual(queries, ["Police officers reviewing maps", "police officers", "officers reviewing", "reviewing maps", "police"])

    def test_stock_clip_uses_channel_fallback_after_scene_terms(self):
        requests = []
        people = {**self.hit(6, 1080, 1920), "tags": "people"}
        people["videos"]["medium"]["url"] = "https://example.test/people.mp4"

        def search(_connection, _key, query, category):
            requests.append((query, category))
            return {"hits": [people] if query == "people" else []}

        connection = mock.Mock()
        connection.execute.return_value.fetchone.return_value = (1,)
        with (
            mock.patch.dict(render.os.environ, {"PIXABAY_API_KEY": "test-key"}),
            mock.patch.object(render, "pixabay_search", side_effect=search),
            mock.patch.object(render, "save_artifact", return_value=(Path("/tmp/people.mp4"), {})),
            mock.patch("urllib.request.urlopen") as download,
        ):
            download.return_value.read.return_value = b"people clip"
            path = render.stock_clip(
                connection, "P-2026-0003",
                {"scene": 3, "asset_query": "Police officers reviewing maps", "keyword_query": "Police officers"},
                set(), 5, "science", ["people"],
            )

        self.assertEqual(path, Path("/tmp/people.mp4"))
        self.assertEqual(requests[-1], ("people", None))

    def test_stock_clip_uses_nearest_footage_when_tags_do_not_match(self):
        hits = {
            "Police officers reviewing maps": [{**self.hit(1, 720, 1280), "tags": "city street"}],
            "police officers": [{**self.hit(2, 1080, 1920), "tags": "people walking"}],
            "police": [{**self.hit(3, 1920, 1080), "tags": "street market"}],
            "officers": [{**self.hit(4, 720, 1280), "tags": "crosswalk"}],
            "officers reviewing": [], "reviewing maps": [], "reviewing": [], "maps": [],
        }
        for entries in hits.values():
            for entry in entries:
                entry["videos"]["medium"]["url"] = f"https://example.test/{entry['id']}.mp4"

        connection = mock.Mock()
        connection.execute.return_value.fetchone.return_value = (1,)
        with (
            mock.patch.dict(render.os.environ, {"PIXABAY_API_KEY": "test-key"}),
            mock.patch.object(render, "pixabay_search", side_effect=lambda _c, _k, q, _cat: {"hits": hits[q]}),
            mock.patch.object(render, "save_artifact", return_value=(Path("/tmp/nearest.mp4"), {})),
            mock.patch("urllib.request.urlopen") as download,
        ):
            download.return_value.read.return_value = b"nearest clip"
            used = set()
            path = render.stock_clip(
                connection, "P-2026-0002",
                {"scene": 2, "asset_query": "Police officers reviewing maps", "keyword_query": "Police officers"},
                used, 5,
            )

        self.assertEqual(path, Path("/tmp/nearest.mp4"))
        self.assertEqual(used, {2})

    def test_unrelated_footage_loses_to_the_channels_subject(self):
        orchid = {**self.hit(1, 1080, 1920), "tags": "orchid, flower, chip shop"}  # one word of "gpu chip" is not a match
        board = {**self.hit(2, 1920, 1080), "tags": "circuit board"}
        for clip in (orchid, board):
            clip["videos"]["medium"]["url"] = "https://example.test/x.mp4"
        connection = mock.Mock()
        connection.execute.return_value.fetchone.return_value = (1,)
        used = set()
        with (
            mock.patch.dict(render.os.environ, {"PIXABAY_API_KEY": "test-key"}),
            mock.patch.object(render, "pixabay_search", side_effect=lambda _c, _k, q, _cat: {"hits": [board] if q == "circuit board" else [orchid]}),
            mock.patch.object(render, "save_artifact", return_value=(Path("/tmp/x.mp4"), {})),
            mock.patch("urllib.request.urlopen") as download,
        ):
            download.return_value.read.return_value = b"x"
            render.stock_clip(connection, "P-2026-0004", {"scene": 1, "asset_query": "GPU pipelines", "keyword_query": "GPU chip"},
                              used, 5, None, ["circuit board"])
        self.assertEqual(used, {2})

    def test_nearest_stock_clip_can_be_shorter_than_the_scene(self):
        clip = {**self.hit(8, 1080, 1920, dur=1), "tags": "police"}
        self.assertEqual(render.nearest_clip([clip], set(), 5, ["police"])["id"], 8)

    def test_scene_never_borrows_another_scenes_footage(self):
        clips = {"scene02_video": "/tmp/scene02.mp4"}
        with self.assertRaisesRegex(RuntimeError, "no selected stock footage"):
            scene_clip(clips, 1)
        self.assertEqual(scene_clip(clips, 2), "/tmp/scene02.mp4")

    def test_assets_fail_with_clear_error_when_no_stock_is_available(self):
        board = {"scenes": [{"scene": 1, "asset_query": "steam engine", "est_duration_s": 5}]}
        with TemporaryDirectory() as directory:
            path = Path(directory) / "storyboard.json"
            path.write_text(json.dumps(board))
            connection = mock.Mock()
            connection.execute.return_value.fetchone.return_value = ({"pixabay_category": "transportation"}, "short-9x16")
            with (
                mock.patch.object(render, "db", return_value=nullcontext(connection)),
                mock.patch.object(render, "latest", return_value=(path, {})),
                mock.patch.object(render, "stock_clip", return_value=None),
            ):
                with self.assertRaisesRegex(RuntimeError, "No Pixabay stock footage"):
                    render.assets({"production_id": "P-2026-0001"})


class Titles(unittest.TestCase):
    def test_no_em_or_en_dashes(self):
        self.assertEqual(no_dashes("Voyager 1 \u2014 still talking"), "Voyager 1, still talking")
        self.assertEqual(no_dashes("Light\u2014slow \u2013 really"), "Light, slow, really")
        self.assertEqual(no_dashes("The Russo\u2013Japanese War \u2014"), "The Russo-Japanese War")


if __name__ == "__main__":
    unittest.main()
