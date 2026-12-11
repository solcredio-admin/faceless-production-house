"""A clip made here, with known cuts, transitions, camera moves, colours, text and clicks, measured back."""
import json, shutil, subprocess, sys, tempfile, unittest, wave
from pathlib import Path
from unittest import mock

import numpy as np
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "backend" / "worker")]
import style_from_reference as ref
import style_registry

FPS, W, H, SECONDS = 30, 360, 640, 2.0


def scene(seed, base):
    """A blocky texture around a base colour, bigger than the frame so it can pan and zoom."""
    rng = np.random.default_rng(seed)
    small = np.clip(np.array(base) + rng.integers(-45, 45, (60, 40, 1)), 0, 255).astype(np.uint8)
    return Image.fromarray(small).resize((W + 240, H + 240), Image.NEAREST)


def view(img, dx=0, zoom=1.0):
    w, h = W / zoom, H / zoom
    x, y = 120 + dx + (W - w) / 2, 120 + (H - h) / 2
    return img.resize((W, H), Image.BILINEAR, box=(x, y, x + w, y + h))


def make_clip(path):
    font = ImageFont.truetype(str(ROOT / "fonts" / "Anton-Regular.ttf"), 56)
    a, b, c, d = scene(1, (20, 30, 90)), scene(2, (150, 40, 40)), scene(3, (30, 120, 60)), scene(4, (160, 130, 40))
    n = int(SECONDS * FPS)
    shots = [[view(a) for _ in range(n)], [view(b, zoom=1 + 0.12 * i / FPS) for i in range(n)],
             [view(c, dx=-2 * min(i, n - 15)) for i in range(n)], [view(d) for _ in range(n)]]  # pan, then hold
    for img in shots[0]:  # one static title
        ImageDraw.Draw(img).text((W / 2, H * 0.3), "SAMPLE TITLE", font=font, fill="white", anchor="mm", stroke_width=3, stroke_fill="black")
    frames = list(shots[0])
    for i in range(1, 15):  # crossfade a to b
        frames.append(Image.blend(shots[0][-1], shots[1][0], i / 15))
    frames += shots[1] + shots[2]  # hard cut b to c
    for i in range(1, 15):  # wipe c to d, left to right
        img = shots[2][-1].copy()
        img.paste(shots[3][0].crop((0, 0, W * i // 15, H)), (0, 0))
        frames.append(img)
    frames += shots[3]
    seconds = len(frames) / FPS
    audio = np.zeros(int(seconds * 16000))
    audio += 0.05 * np.sin(2 * np.pi * 220 * np.arange(len(audio)) / 16000)
    rng = np.random.default_rng(9)
    for t in (2.2, 4.5, 6.7):
        audio[int(t * 16000):int(t * 16000) + 480] += rng.uniform(-0.8, 0.8, 480)
    wav = path.with_suffix(".wav")
    with wave.open(str(wav), "wb") as f:
        f.setnchannels(1); f.setsampwidth(2); f.setframerate(16000)
        f.writeframes((np.clip(audio, -1, 1) * 32767).astype(np.int16).tobytes())
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(FPS),
                    "-i", "-", "-i", str(wav), "-c:v", "libx264", "-crf", "18", "-pix_fmt", "yuv420p", "-c:a", "aac", str(path)],
                   input=b"".join(img.convert("RGB").tobytes() for img in frames), check=True)


class FromReference(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp())
        cls.clip = cls.tmp / "made-here.mp4"
        make_clip(cls.clip)
        cls.styles = cls.tmp / "styles"
        shutil.copytree(style_registry.STYLES, cls.styles)
        cls.patches = [mock.patch.object(style_registry, "STYLES", cls.styles), mock.patch.object(ref, "LOG", cls.tmp / "log" / "s.log")]
        for p in cls.patches:
            p.start()
        cls.a = ref.analyse(cls.clip, cls.tmp)
        cls.folder = ref.from_reference(str(cls.clip), "test-draft", False)

    @classmethod
    def tearDownClass(cls):
        for p in cls.patches:
            p.stop()
        shutil.rmtree(cls.tmp)

    def test_cuts_transitions_and_motion(self):
        self.assertEqual(self.a["cuts"], 3, self.a["shot_lengths"])
        self.assertEqual(dict(self.a["transitions"]), {"crossfade": 1, "cut": 1, "wipe": 1})
        self.assertLessEqual({"static", "push-in"}, set(self.a["motion"]), self.a["motion"])
        self.assertTrue({"pan-left", "pan-right"} & set(self.a["motion"]), self.a["motion"])

    def test_text_audio_and_palette(self):
        self.assertGreater(self.a["text"]["frames_with_text"], 0)
        self.assertAlmostEqual(self.a["text"]["median_center_y"], 0.3, delta=0.05)
        self.assertEqual(self.a["transients_on_cuts"], 3)
        self.assertIsNotNone(self.a["loudness"]["integrated_lufs"])

    def test_draft_is_valid_unregistered_and_holds_no_media_or_words(self):
        self.assertNotIn("test-draft", style_registry.find())
        with self.assertRaises(ValueError):
            style_registry.load("test-draft")
        style_registry.load("test-draft", draft=True)
        files = [p for p in self.folder.rglob("*") if p.is_file()]
        self.assertEqual({p.suffix for p in files} - {".json", ".md", ".txt", ".ass", ""}, set())
        text = "".join(p.read_text() for p in files)
        self.assertNotIn("TITLE", text)
        self.assertNotRegex(text, "[—–]")
        self.assertIn("made-here.mp4", (self.tmp / "log" / "s.log").read_text())

    def test_approval_needs_the_todo_filled_in(self):
        with self.assertRaises(SystemExit):
            ref.approve("test-draft", ["history"])
        skill = self.folder / "SKILL.md"
        original = skill.read_text()
        skill.write_text(original.replace("TODO", "Done"))
        registry = (self.styles / "registry.json").read_text()
        try:
            ref.approve("test-draft", ["history"])
            self.assertIn("test-draft", style_registry.find("history"))
        finally:
            (self.styles / "registry.json").write_text(registry)
            (self.folder / "DRAFT").write_text("x\n")
            skill.write_text(original)

    def test_url_needs_the_rights_flag_and_download_is_deleted(self):
        with self.assertRaises(SystemExit):
            ref.from_reference("https://example.com/v", "from-url", False)
        seen = []

        def fake(url, folder):
            seen.append(Path(shutil.copy(self.clip, Path(folder) / "ref.mp4")))
            return seen[0]
        with mock.patch.object(ref, "download", fake):
            folder = ref.from_reference("https://example.com/v", "from-url", True)
        self.assertFalse(seen[0].exists() or seen[0].parent.exists())
        self.assertIn("https://example.com/v", (folder / "reference" / "analysis.md").read_text())


if __name__ == "__main__":
    unittest.main()
