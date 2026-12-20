"""Phase 12: an episode is drawn chapter by chapter, and a failed chapter does not cost the finished ones. Needs ffmpeg."""
import json, shutil, subprocess, sys, tempfile, unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parents[1] / "backend" / "worker")]
import chapters
import motion_plan
import render


def episode(chapter_of=(0, 0, 1, 1, 2, 2, 3)):
    scenes, words, t = [], [], 0.11
    for i, n in enumerate(chapter_of, 1):
        text = f"Scene {i} says the harbour kept {i}0 ships."
        scenes.append({"scene": i, "narration": text, "highlight_words": ["harbour"], "chapter": n})
        for w in text.split():
            words.append({"w": w, "s": round(t, 3), "e": round(t + 0.2, 3)})
            t += 0.2537
    board = {"scenes": scenes, "chapters": [{"title": f"Part {n}", "question": "Why?", "model": "A gate."} for n in range(4)]}
    audio_s = round(t, 3)
    return {"production_id": "P-1", "storyboard": board, "words": words, "audio_s": audio_s, "motion_plan": motion_plan.build_plan("flat-2d", board, words, audio_s),
            "render": {"width": 1920, "height": 1080, "fps": 30, "subtitle_margin_v": 90}, "brand": {"accent": "#38BDF8"}, "sfx": [], "music": None,
            "visuals": "stock", "footage": [{"scene": i, "id": i, "sha256": str(i)} for i in range(1, len(scenes) + 1)]}


class Split(unittest.TestCase):
    def test_chapters_add_up_to_the_episode(self):
        ep = episode()
        parts = chapters.split(ep)
        total = render.scene_times(ep["storyboard"]["scenes"], ep["words"], ep["audio_s"])[-1][1]
        self.assertEqual(sum(round(p["motion_plan"]["duration_s"] * 30) for p in parts), round(total * 30))
        self.assertEqual([w["w"] for p in parts for w in p["words"]], [w["w"] for w in ep["words"]])
        self.assertEqual(sum(len(p["motion_plan"]["counters"]) for p in parts), len(ep["motion_plan"]["counters"]))
        for p in parts:
            motion_plan.validate(p["motion_plan"])
            self.assertEqual(p["motion_plan"]["scenes"][0]["start"], 0)
            self.assertAlmostEqual(render.scene_times(p["storyboard"]["scenes"], p["words"], p["audio_s"])[-1][1], p["motion_plan"]["duration_s"], places=3)
            self.assertTrue(p["motion_plan"]["text"])     # every chapter opens with its title

    def test_only_a_changed_chapter_is_drawn_again(self):
        ep = episode()
        before = [chapters.fingerprint(p, "libx264") for p in chapters.split(ep)]
        ep["footage"][3]["sha256"] = "new"                # scene 4 is in the second chapter
        after = [chapters.fingerprint(p, "libx264") for p in chapters.split(ep)]
        self.assertEqual([a == b for a, b in zip(before, after)], [True, False, True, True])


@unittest.skipUnless(shutil.which("ffmpeg"), "needs ffmpeg")
class Resume(unittest.TestCase):
    def test_a_failed_chapter_keeps_the_finished_ones(self):
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            ep, files = episode(), {"narration": d / "n.wav"}
            subprocess.run(["ffmpeg", "-loglevel", "error", "-f", "lavfi", "-i", f"sine=f=220:d={ep['audio_s']}", str(files["narration"])], check=True)
            for i in range(1, 8):
                files[f"scene{i}"] = d / f"s{i}.mp4"
                subprocess.run(["ffmpeg", "-loglevel", "error", "-f", "lavfi", "-i", "testsrc2=s=640x360:r=30:d=3", "-pix_fmt", "yuv420p", str(files[f"scene{i}"])], check=True)
            drawn, broken = [], [True]

            def draw(part, folder):
                drawn.append(part["storyboard"]["chapter"]["title"])
                if drawn[-1] == "Part 2" and broken[0]:
                    raise RuntimeError("Blender crashed")
                return None, None

            def attempt(name):
                (d / name).mkdir()
                return chapters.render_episode(d / name, ep, files, HERE.parents[1] / "fonts", "libx264", d / "keep", draw, lambda: None)

            with self.assertRaises(RuntimeError):
                attempt("one")
            self.assertEqual(drawn, ["Part 0", "Part 1", "Part 2"])
            broken[0] = False
            drawn.clear()
            mp4 = attempt("two")
            self.assertEqual(drawn, ["Part 2", "Part 3"])
            probe = json.loads(subprocess.run(["ffprobe", "-v", "error", "-count_frames", "-show_streams", "-of", "json", str(mp4)], capture_output=True, text=True, check=True).stdout)["streams"]
            frames = sum(round(p["motion_plan"]["duration_s"] * 30) for p in chapters.split(ep))
            self.assertEqual((probe[0]["width"], probe[0]["height"], int(probe[0]["nb_read_frames"])), (1920, 1080, frames))
            self.assertEqual(probe[1]["codec_type"], "audio")


if __name__ == "__main__":
    unittest.main()
