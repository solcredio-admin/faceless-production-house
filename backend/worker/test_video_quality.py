import shutil, unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

from analytics import hook_retention
from learning import audience_lines
from production import TrustedRedirects, about, generation_targets, pick_hook, trusted, with_hook
from render import encode_shots, run, shot_frames
from sound import SFX, audio_graph, cue_times, library_sfx, library_track, prepare, synth, synth_bed

CFG = {"banned_phrases": ["did you know"], "short": {"min_words": 110, "max_words": 190, "target_words": 150}}


class Hook(unittest.TestCase):
    def test_picks_the_concrete_short_line_and_rejects_the_rest(self):
        reply = ("1. Did you know ships sink?\n2. Something happened at sea a long time ago.\n"
                 "3. The Titanic sank in 1912.\n4. In this video you will learn about the Titanic.\n5. It sank in 1913.")
        self.assertEqual(pick_hook(reply, {"numbers": ["1912"]}, CFG, 12), "The Titanic sank in 1912.")
        self.assertIsNone(pick_hook("too short.", {"numbers": []}, CFG, 12))

    def test_replaces_the_models_opening(self):
        self.assertEqual(with_hook("Hello there. It sank.", "The Titanic sank."), "The Titanic sank. It sank.")

    def test_a_learned_profile_can_not_loosen_past_the_cap(self):
        self.assertEqual(generation_targets(CFG, {"max_hook_words": 22})[0]["max_hook_words"], 12)

    def test_second_sources_are_allow_listed(self):
        self.assertTrue(trusted("https://www.britannica.com/topic/x"))
        for bad in ("http://nasa.gov/x", "https://britannica.com.evil.io/x", "https://evilgov/x", "https://nasa.gov/a.pdf"):
            self.assertFalse(trusted(bad), bad)


    def test_redirects_off_the_allow_list_are_not_followed(self):
        self.assertIsNone(TrustedRedirects().redirect_request(None, None, 302, "", {}, "http://127.0.0.1/x"))

    def test_second_source_must_be_about_the_same_subject(self):
        self.assertTrue(about("Apollo 13 | NASA", "Apollo 13"))
        self.assertFalse(about("Apollo 11 Mission Overview", "Apollo 13"))


class Shots(unittest.TestCase):
    def test_long_scene_is_cut_on_words_and_frames_add_up(self):
        shots = shot_frames(0.0, 7.0, [0.0, 2.2, 4.8, 6.9], 30)
        self.assertEqual(shots, [66, 78, 66])
        self.assertEqual(sum(shots), 210)

    def test_short_scene_stays_whole(self):
        self.assertEqual(shot_frames(1.0, 3.4, [], 30), [72])


class Audience(unittest.TestCase):
    def test_curve_and_lessons(self):
        self.assertEqual(hook_retention([[0.01, 1.0], [0.1, 0.6], [0.5, 0.2]]), 0.6)
        self.assertIsNone(hook_retention([]))
        self.assertEqual(audience_lines([("a", 0.9)] * 3), [])
        self.assertIn('"best"', audience_lines([("best", 0.9), ("b", 0.8), ("c", 0.5), ("worst", 0.1)])[0])


class Reuse(unittest.TestCase):
    def test_same_timing_makes_no_new_files(self):
        with TemporaryDirectory() as tmp:
            cue = Path(tmp) / "cues.json"
            cue.write_text("[]")
            key = {"times": [[0, 1.5]], "music": False, "sfx": False}
            with mock.patch("sound.latest", return_value=(cue, {"key": key})), mock.patch("sound.save_artifact") as save:
                self.assertEqual(prepare(None, "P-1", [(0, 1.5)], {"music": False, "sfx": False}), (None, []))
                save.assert_not_called()
            with mock.patch("sound.latest", return_value=(cue, {})), mock.patch("sound.save_artifact") as save:   # supplied by hand
                prepare(None, "P-1", [(0, 9.0)], {"music": False})
                save.assert_not_called()

    def test_accents_add_pops_without_colliding_with_whooshes(self):
        cues = cue_times([(0.0, 3.0), (3.0, 6.0)], accent_times=[1.4, 2.8, 4.5])
        # 2.8 is within 0.35s of the 2.85 whoosh so it is skipped; 1.4 and 4.5 get pops
        self.assertEqual(cues, [("sfx_hit", 0.0), ("sfx_pop", 1.4), ("sfx_whoosh", 2.85), ("sfx_pop", 4.5)])

    def test_licensed_sfx_and_mood_music_are_picked_when_present(self):
        import json, os
        with TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            sfx_dir = tmp / "sfx"
            (sfx_dir / "crisp").mkdir(parents=True)
            whoosh = sfx_dir / "crisp" / "whoosh-abc.wav"
            whoosh.write_bytes(b"RIFF")
            manifest = tmp / "manifest.json"
            manifest.write_text(json.dumps({"files": [{"file": "crisp/whoosh-abc.wav", "pack": "crisp", "kind": "whoosh"}]}))
            self.assertEqual(library_sfx("P-1", "sfx_whoosh", pack="crisp", manifest=manifest, sfx_dir=sfx_dir), whoosh)
            self.assertIsNone(library_sfx("P-1", "sfx_pop", pack="crisp", manifest=manifest, sfx_dir=sfx_dir))
            music_dir = tmp / "music"
            (music_dir / "curious").mkdir(parents=True)
            track = music_dir / "curious" / "bright.mp3"
            track.write_bytes(b"ID3")
            (music_dir / "other.mp3").write_bytes(b"ID3")
            with mock.patch.dict(os.environ, {"MUSIC_DIR": str(music_dir)}):
                self.assertEqual(library_track("P-1", mood="curious"), track)


@unittest.skipUnless(shutil.which("ffmpeg"), "needs ffmpeg")
class Ffmpeg(unittest.TestCase):
    def test_shots_and_sound_render(self):
        cfg = {"width": 270, "height": 480, "fps": 30}
        with TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", "testsrc=s=640x360:r=30:d=2", str(tmp / "clip.mp4")])
            shots = encode_shots(tmp / "clip.mp4", 2, 0.0, 6.0, [], cfg, tmp / "seg", ["-c:v", "libx264", "-preset", "ultrafast"])
            frames = [int(run(["ffprobe", "-v", "error", "-count_frames", "-select_streams", "v:0", "-show_entries",
                               "stream=nb_read_frames", "-of", "csv=p=0", str(p)]).stdout.strip()) for p in shots]
            self.assertEqual(frames, [60, 60, 60])
            voice = synth("sine=f=300:d=3", "volume=0.5", tmp / "voice.wav")
            files = [voice, synth_bed("P-1", 3.0, tmp / "bed.m4a"), synth(*SFX["sfx_hit"][:2], tmp / "hit.wav"),
                     synth(*SFX["sfx_whoosh"][:2], tmp / "whoosh.wav")]
            cues = [{"at_s": at, "gain_db": -10} for _, at in cue_times([(0, 1.5), (1.5, 3.0)])]
            inputs = [x for f in files for x in ("-i", str(f))]
            run(["ffmpeg", "-y", "-loglevel", "error", *inputs, "-filter_complex", audio_graph(0, "volume=1.0", files[1], cues, 3.0),
                 "-map", "[a]", str(tmp / "mix.wav")])
            self.assertGreater((tmp / "mix.wav").stat().st_size, 500_000)


if __name__ == "__main__":
    unittest.main()
