import json
import re
import subprocess
import tempfile
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

import render_worker as rw
from compose import composite

CFG = {"url": "http://127.0.0.1:9", "token": "t", "name": "mac", "host": "mac", "encoder": "libx264"}


class Outage(unittest.TestCase):
    def test_stops_claiming_after_two_minutes_without_an_answer(self):
        now = [0.0]
        with tempfile.TemporaryDirectory() as nas:
            api = rw.Api({**CFG, "nas": Path(nas)}, clock=lambda: now[0])
            with mock.patch.object(api, "json", side_effect=urllib.error.URLError("down")) as claim, \
                 mock.patch.object(api, "open", side_effect=urllib.error.URLError("down")) as probe:
                now[0] = 119
                rw.step(api)
                self.assertEqual((claim.call_count, probe.call_count), (1, 0))
                now[0] = 120
                rw.step(api)
                self.assertEqual((claim.call_count, probe.call_count), (1, 1))  # only the health probe

    def test_no_claim_while_the_nas_is_not_mounted(self):
        api = rw.Api({**CFG, "nas": Path("/nonexistent/staging")})
        with mock.patch.object(api, "json") as claim:
            rw.step(api)
        claim.assert_not_called()


class Beats(unittest.TestCase):
    def test_beats_repeatedly_and_notices_a_taken_job(self):
        api = rw.Api({**CFG})
        taken = urllib.error.HTTPError("u", 409, "gone", {}, None)
        with mock.patch.object(api, "json", side_effect=[{}, {}, taken, taken, taken, taken, taken, taken]) as call, \
             mock.patch.object(rw.subprocess, "run") as stop_children:
            beat = rw.Heartbeat(api, 7, interval=0.01)
            beat.start()
            self.assertTrue(beat.lost.wait(2))
            beat.done.set()
            beat.join(2)
        self.assertEqual(stop_children.call_args.args[0][:2], ["pkill", "-P"])
        self.assertGreaterEqual(call.call_count, 3)
        with self.assertRaisesRegex(RuntimeError, "took this job back"):
            beat.check()
        self.assertEqual(rw.HEARTBEAT_S, 20)


class KeepsWork(unittest.TestCase):
    def test_corrupt_nas_copy_keeps_local_work_and_reports_failure(self):
        with tempfile.TemporaryDirectory() as tmp:
            api = rw.Api({**CFG, "work": Path(tmp) / "work", "nas": Path(tmp) / "nas"})

            def composite(work, *_):
                (work / "final.mp4").write_bytes(b"render")
                return work / "final.mp4"

            inputs = {"production_id": "P-1", "storyboard": {"scenes": []}, "motion_plan": {"text": [], "counters": [], "callouts": [], "scenes": []}}
            with mock.patch.object(api, "json", return_value={}) as call, \
                 mock.patch.object(rw, "fetch", return_value=(inputs, {})), \
                 mock.patch.object(rw, "composite", side_effect=composite), \
                 mock.patch.object(rw.shutil, "copyfile", side_effect=lambda s, d: Path(d).write_bytes(b"torn")), \
                 mock.patch.object(rw, "report") as report:
                self.assertFalse(rw.run_job(api, {"id": 3}))
            report.assert_not_called()
            self.assertEqual([p.read_bytes() for p in api.cfg["work"].glob("job-3-*/final.mp4")], [b"render"])
            self.assertFalse((api.cfg["nas"] / "P-1/job-3/final.mp4").exists())
            self.assertIn("/remote/jobs/3/fail", [c.args[1] for c in call.call_args_list])


def ffmpeg(*args):
    return subprocess.run(["ffmpeg", "-hide_banner", "-y", *map(str, args)], capture_output=True, text=True, check=True).stderr


class Composite(unittest.TestCase):
    def test_videotoolbox_and_true_peak_limit_with_hot_audio(self):
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            ffmpeg("-f", "lavfi", "-i", "testsrc2=s=1280x720:r=30:d=2", "-pix_fmt", "yuv420p", work / "clip.mp4")
            # spiky "speech" and a +24 dB effect: both would clip without the limiter
            ffmpeg("-f", "lavfi", "-i", "aevalsrc=0.05*sin(2*PI*300*t)+0.9*lt(mod(t\\,0.25)\\,0.002):s=48000:d=4", work / "voice.wav")
            ffmpeg("-f", "lavfi", "-i", "sine=f=2000:r=48000:d=0.5", "-af", "volume=24dB", work / "loud.wav")
            inputs = {"render": {"width": 1080, "height": 1920, "fps": 30, "subtitle_margin_v": 420}, "brand": {"accent": "#38bdf8"},
                      "storyboard": {"scenes": [{"scene": 1, "narration": "Hello there. Bye now."}]}, "audio_s": 4.0,
                      "words": [{"w": w, "s": i, "e": i + 0.5} for i, w in enumerate(["Hello", "there.", "Bye", "now."])],
                      "sfx": [{"at_s": 1.0, "gain_db": 0}]}
            files = {"scene1": work / "clip.mp4", "narration": work / "voice.wav", "sfx0": work / "loud.wav"}
            mp4 = composite(work, inputs, files, None, rw.FONTS, "videotoolbox")
            stats = ffmpeg("-nostats", "-i", mp4, "-af", "ebur128=peak=true", "-f", "null", "-")
            probe = json.loads(subprocess.run(["ffprobe", "-v", "error", "-show_streams", "-of", "json", str(mp4)],
                                              capture_output=True, check=True).stdout)["streams"]
        peak = float(re.findall(r"Peak:\s+(-?[\d.]+) dBFS", stats)[-1])
        self.assertLessEqual(peak, -1.5)
        video = next(x for x in probe if x["codec_type"] == "video")
        self.assertEqual((video["codec_name"], video["width"], video["height"]), ("h264", 1080, 1920))
        self.assertLessEqual(int(video["bit_rate"]), 8_000_000 + 16_000_000 / 4)


if __name__ == "__main__":
    unittest.main()
