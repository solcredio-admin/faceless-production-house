"""Unit tests for Phase 11: Multimodal QA, Surgical Auto-Revision & Graduated Autonomy."""
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import multimodal_qa
import revise


class TestMultimodalDiagnostics(unittest.TestCase):
    def test_keyframe_timestamps_covers_hook_scenes_caption_and_final(self):
        scenes = [
            {"scene": 1, "start_s": 0.0, "end_s": 10.0},
            {"scene": 2, "start_s": 10.0, "end_s": 22.0},
            {"scene": 3, "start_s": 22.0, "end_s": 35.0},
        ]
        words = [{"word": f"w{i}", "start": 15.0 + i * 0.15} for i in range(10)]
        stamps = multimodal_qa.keyframe_timestamps(35.0, scenes, words)
        labels = [s["label"] for s in stamps]
        self.assertIn("hook", labels)
        self.assertIn("final", labels)
        self.assertTrue(any(l.startswith("scene_") for l in labels))

    def test_parse_silence_gaps_ignores_edges_flags_mid_video(self):
        stderr = (
            "[silencedetect] silence_start: 0.0\n"
            "[silencedetect] silence_end: 0.35 | silence_duration: 0.35\n"
            "[silencedetect] silence_start: 12.4\n"
            "[silencedetect] silence_end: 14.1 | silence_duration: 1.7\n"
            "[silencedetect] silence_start: 44.7\n"
            "[silencedetect] silence_end: 45.0 | silence_duration: 0.3\n"
        )
        gaps = multimodal_qa.parse_silence_gaps(stderr, 45.0)
        self.assertEqual(len(gaps), 1)
        self.assertEqual(gaps[0]["start_s"], 12.4)
        self.assertEqual(gaps[0]["duration_s"], 1.7)

    def test_speech_rate_and_frame_stats(self):
        steady = [{"word": "x", "start": i * 0.38} for i in range(90)]
        stats = multimodal_qa.speech_rate_stats(steady, 35.0)
        self.assertTrue(stats["ok"])
        self.assertGreater(stats["wpm"], 120)

        bad_frames = multimodal_qa.analyze_frame_stats([
            {"label": "hook", "yavg": 8.0, "ymin": 0.0, "ymax": 20.0},
            {"label": "scene_2", "yavg": 120.0, "ymin": 115.0, "ymax": 128.0},
        ])
        self.assertFalse(bad_frames["ok"])
        self.assertEqual(len(bad_frames["issues"]), 2)


    def test_a_loud_music_file_is_not_a_defect(self):
        """The mix sets voice and music levels itself, so the source file's own loudness says nothing about the video."""
        with tempfile.TemporaryDirectory() as tmp:
            made = {}
            for kind, name, source in (("render", "r.mp4", "sine=f=300:d=4"), ("narration", "n.wav", "sine=f=300:d=4,volume=-20dB"), ("music", "m.wav", "sine=f=200:d=4,volume=10dB")):
                made[kind] = Path(tmp) / name
                video = ["-f", "lavfi", "-i", "testsrc=s=320x240:d=4", "-shortest"] if kind == "render" else []
                subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", source, *video, str(made[kind])], check=True)

            def latest(c, pid, kind):
                if kind not in made:
                    raise RuntimeError(kind)
                return made[kind], {"duration_s": 4}
            conn = mock.Mock(); conn.execute.return_value.fetchone.return_value = [{}]
            with mock.patch("production.latest", latest):
                report = multimodal_qa.inspect_production(conn, "P-1")
        self.assertTrue(report["inspected"])
        self.assertEqual(report["audio"]["issues"], [])


class TestSurgicalDiagnosisAndAutonomy(unittest.TestCase):
    def test_diagnose_surgical_target_routes_to_narrowest_stage(self):
        self.assertEqual(multimodal_qa.diagnose_surgical_target(["weak_hook"], "slow opening"), ("script", "scripting"))
        self.assertEqual(multimodal_qa.diagnose_surgical_target(["subtitles"], "clipped caption"), ("subtitles", "subtitles"))
        self.assertEqual(multimodal_qa.diagnose_surgical_target(["bad_visuals"], "broken 3d prop"), ("motion", "animating"))
        self.assertEqual(multimodal_qa.diagnose_surgical_target(["bad_voice"], "pronunciation slip"), ("audio", "tts"))
        # a real verdict: "scene" in the notes used to send this to a redraw
        self.assertEqual(multimodal_qa.diagnose_surgical_target(["visuals", "weak_hook"], "The hook is generic. In scene 4 the asset query does not match the voice."), ("script", "scripting"))
        self.assertEqual(multimodal_qa.diagnose_surgical_target(["visuals"], "Scene 2 shows a waterfall"), ("motion", "animating"))
        self.assertEqual(multimodal_qa.diagnose_surgical_target(["weak_hook", "boring_topic"], "dull hook"), (None, None))
        self.assertEqual(multimodal_qa.diagnose_surgical_target(["boring_topic"], "dull subject"), (None, None))
        for k in ("script", "audio", "subtitles", "motion"):
            self.assertIn(k, revise.SURGICAL_TARGETS)

    def test_spot_check_sampling_is_deterministic_and_roughly_uniform(self):
        picks = [multimodal_qa.should_spot_check(f"P-2026-12-{i:04d}", 10) for i in range(200)]
        self.assertTrue(5 <= sum(picks) <= 35, f"Expected ~20 spot checks out of 200, got {sum(picks)}")
        self.assertEqual(
            multimodal_qa.should_spot_check("P-2026-12-0042", 10),
            multimodal_qa.should_spot_check("P-2026-12-0042", 10),
        )

    def test_circuit_breaker_triggers_on_retention_drop_rejection_spike_or_strike(self):
        cfg = {"retention_drop_pct": 20, "max_rejection_rate_pct": 65, "min_rejection_sample": 5}
        # Healthy channel
        tripped, _ = multimodal_qa.check_circuit_breaker({
            "recent_7d_retention": 58.0, "recent_7d_count": 4,
            "rolling_median_retention": 60.0, "rolling_count": 10,
            "recent_reviews": 8, "recent_rejection_rate_pct": 25.0, "platform_strikes": 0,
        }, cfg)
        self.assertFalse(tripped)

        # >20% retention drop
        tripped, reason = multimodal_qa.check_circuit_breaker({
            "recent_7d_retention": 40.0, "recent_7d_count": 4,
            "rolling_median_retention": 60.0, "rolling_count": 10,
            "recent_reviews": 4, "recent_rejection_rate_pct": 20.0, "platform_strikes": 0,
        }, cfg)
        self.assertTrue(tripped)
        self.assertIn("retention dropped", reason)

        # Rejection spike
        tripped, reason = multimodal_qa.check_circuit_breaker({
            "recent_reviews": 6, "recent_rejection_rate_pct": 83.3, "platform_strikes": 0,
        }, cfg)
        self.assertTrue(tripped)
        self.assertIn("rejection rate", reason)

        # Platform strike
        tripped, reason = multimodal_qa.check_circuit_breaker({"platform_strikes": 1}, cfg)
        self.assertTrue(tripped)
        self.assertIn("strike", reason.lower())


if __name__ == "__main__":
    unittest.main()
