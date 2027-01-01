import json
import re
import subprocess
import tempfile
import unittest
import urllib.error
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

import render_worker as rw
import llm
from compose import composite

CFG = {"url": "http://127.0.0.1:9", "token": "t", "name": "mac", "host": "mac", "encoder": "libx264"}
PLAN = {"text": [], "counters": [], "callouts": [], "scenes": [{"scene": 1, "transition": "cut"}]}


class Outage(unittest.TestCase):
    def test_stops_claiming_after_two_minutes_without_an_answer(self):
        now = [0.0]
        api = rw.Api(dict(CFG), clock=lambda: now[0])
        with mock.patch.object(api, "json", side_effect=urllib.error.URLError("down")) as claim, \
             mock.patch.object(api, "open", side_effect=urllib.error.URLError("down")) as probe:
            now[0] = 119
            rw.step(api)
            self.assertEqual((claim.call_count, probe.call_count), (1, 0))
            now[0] = 120
            rw.step(api)
            self.assertEqual((claim.call_count, probe.call_count), (1, 1))  # only the health probe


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
    def job(self, tmp, attempts=1, **patches):
        """One render job with everything outside this module replaced. -> (result, API paths called, bodies)"""
        api = rw.Api({**CFG, "work": Path(tmp)})
        inputs = {"production_id": "P-1", "storyboard": {"scenes": []}, "words": [], "motion_plan": json.loads(json.dumps(PLAN))}

        def composite(work, *_):
            (work / "final.mp4").write_bytes(b"render")
            return work / "final.mp4"

        fakes = {"fetch": lambda *a: (inputs, {}), "render_backdrop": lambda plan, out: out, "composite": composite,
                 "report": lambda *a: {"production_id": "P-1", "mb": 1}, **patches}
        with mock.patch.object(api, "json", return_value={}) as call, mock.patch.multiple(rw, **fakes):
            try:
                done = rw.run_job(api, {"id": 3, "attempts": attempts})
            except SystemExit:
                done = "stopped"
        return done, {c.args[1].rsplit("/", 1)[-1]: c.args[2] for c in call.call_args_list if len(c.args) > 2}

    def design(self, asked):
        def made(part, call):
            asked.append(1)
            part["motion_plan"]["scenes"][0]["shows"] = "a box"
        return mock.Mock(design=made)

    def test_a_second_try_reuses_the_design_and_a_failing_one_is_dropped(self):
        def broken(plan, out):
            raise RuntimeError("Blender crashed")
        with tempfile.TemporaryDirectory() as tmp:
            asked = []
            done, sent = self.job(tmp, scene_design=self.design(asked), render_backdrop=broken)
            self.assertFalse(done)
            self.assertIn("Blender crashed", sent["fail"]["error"])
            self.assertTrue(self.job(tmp, 2, scene_design=self.design(asked))[0])
            self.assertEqual(len(asked), 1)                                    # its tokens are paid once
            self.job(tmp, 2, scene_design=self.design(asked), render_backdrop=broken)
            self.assertEqual(list((Path(tmp) / "drawn").iterdir()), [])        # maybe the design is what fails
            self.assertEqual(list(Path(tmp).glob("job-*")), [])

    def test_used_up_limits_and_a_restart_hand_the_job_back_unharmed(self):
        until = datetime(2027, 1, 1, tzinfo=timezone.utc)
        with tempfile.TemporaryDirectory() as tmp:
            done, sent = self.job(tmp, scene_design=mock.Mock(design=mock.Mock(side_effect=llm.BudgetWait("used up", until))))
            self.assertFalse(done)
            self.assertEqual(sent["release"]["retry_at"], until.isoformat())
            self.assertNotIn("fail", sent)
            done, sent = self.job(tmp, scene_design=self.design([]), render_backdrop=mock.Mock(side_effect=SystemExit(0)))
            self.assertEqual((done, sent["release"]), ("stopped", {"worker": "mac"}))
            self.assertTrue(list((Path(tmp) / "drawn").glob("P-1-*/design.json")))

    def test_timeout_and_upload_failure_on_second_attempt_keep_drawn_frames(self):
        with tempfile.TemporaryDirectory() as tmp:
            done, _ = self.job(tmp, 2, scene_design=self.design([]),
                               render_backdrop=mock.Mock(side_effect=subprocess.TimeoutExpired(["blender"], 14400)))
            self.assertFalse(done)
            self.assertTrue(list((Path(tmp) / "drawn").glob("P-1-*/design.json")))
            done, _ = self.job(tmp, 2, scene_design=self.design([]),
                               report=mock.Mock(side_effect=RuntimeError("upload failed")))
            self.assertFalse(done)
            self.assertTrue(list((Path(tmp) / "drawn").glob("P-1-*/design.json")))

    def test_frames_that_cannot_be_assembled_twice_are_drawn_again(self):
        with tempfile.TemporaryDirectory() as tmp:
            done, _ = self.job(tmp, 2, scene_design=self.design([]), composite=mock.Mock(side_effect=RuntimeError("bad frame")))
            self.assertFalse(done)
            self.assertFalse(list((Path(tmp) / "drawn").glob("P-1-*")))

    def test_storyboard_job_hands_back_on_sigterm(self):
        api = rw.Api({**CFG, "work": Path(tempfile.gettempdir())})
        reply = lambda method, path, *a: {"system": "s", "prompt": "p", "schema": {}} if "/inputs" in path else {}
        with mock.patch.object(api, "json", side_effect=reply) as call, \
             mock.patch.object(rw.llm, "ask", side_effect=SystemExit(0)):
            with self.assertRaises(SystemExit):
                rw.storyboard_job(api, 9)
        self.assertTrue(any(c.args[1] == "/remote/jobs/9/release" for c in call.call_args_list))


def ffmpeg(*args):
    return subprocess.run(["ffmpeg", "-hide_banner", "-y", *map(str, args)], capture_output=True, text=True, check=True).stderr


class Composite(unittest.TestCase):
    def test_videotoolbox_and_true_peak_limit_with_hot_audio(self):
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            (work / "scenes").mkdir()
            ffmpeg("-f", "lavfi", "-i", "testsrc2=s=720x1280:r=30:d=4.5", work / "scenes" / "%05d.jpg")
            # spiky "speech" and a +24 dB effect: both would clip without the limiter
            ffmpeg("-f", "lavfi", "-i", "aevalsrc=0.05*sin(2*PI*300*t)+0.9*lt(mod(t\\,0.25)\\,0.002):s=48000:d=4", work / "voice.wav")
            ffmpeg("-f", "lavfi", "-i", "sine=f=2000:r=48000:d=0.5", "-af", "volume=24dB", work / "loud.wav")
            inputs = {"render": {"width": 1080, "height": 1920, "fps": 30, "subtitle_margin_v": 420}, "brand": {"accent": "#38bdf8"},
                      "storyboard": {"scenes": [{"scene": 1, "narration": "Hello there. Bye now."}]}, "audio_s": 4.0,
                      "words": [{"w": w, "s": i, "e": i + 0.5} for i, w in enumerate(["Hello", "there.", "Bye", "now."])],
                      "sfx": [{"at_s": 1.0, "gain_db": 0}]}
            files = {"narration": work / "voice.wav", "sfx0": work / "loud.wav"}
            mp4 = composite(work, inputs, files, None, rw.FONTS, "videotoolbox", work / "scenes")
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
