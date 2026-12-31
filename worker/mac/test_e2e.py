"""One 20 second sample project through the whole flow, on this Mac only:
real Postgres (throwaway) + real VM API -> feeder queues render -> renderer (Blender + ffmpeg)
-> upload -> the VM's own media QA.

Needs postgresql@17 (PG_BIN), uvicorn in .venv and the pinned Blender; otherwise it is skipped. Takes a few minutes.
Set E2E_KEEP=<dir> to keep the finished MP4.
"""
import hashlib, http.server, json, os, re, shutil, socket, subprocess, sys, tempfile, threading, time, unittest, urllib.error, urllib.request
from pathlib import Path

import numpy as np
import soundfile as sf

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
BACKEND = REPO / "backend" / "worker"
PG_BIN = Path(os.environ.get("PG_BIN", "/opt/homebrew/opt/postgresql@17/bin"))
BLENDER = Path(json.loads((HERE / "motion/config.json").read_text())["blender"])
TOKEN, AUDIO_S = "e2e-token", 19.6
sys.path.insert(0, str(BACKEND))

# Dense like real narration (long music-only stretches would pull the mix below -14), with one pause to measure ducking.
SCENES = [("This little probe left home decades ago and it has never stopped.", 0.3, []),
          ("It is now 24 billion kilometres away from the warm Sun.", 8.0, []),
          ("Its tiny radio still calls Earth every single day from the dark.", 13.1, ["radio"])]


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def ffmpeg(*args):
    return subprocess.run(["ffmpeg", "-hide_banner", "-y", *map(str, args)], capture_output=True, check=True)


def level(mp4, freq, start, dur):
    """Mean level in dB of a narrow band around freq."""
    band = f"bandpass=f={freq}:width_type=h:w=40"
    err = ffmpeg("-ss", start, "-t", dur, "-i", mp4, "-vn", "-af", f"{band},{band},volumedetect", "-f", "null", "-").stderr.decode()
    return float(re.search(r"mean_volume: (-?[\d.]+) dB", err).group(1))


def frame(mp4, t):
    raw = ffmpeg("-ss", t, "-i", mp4, "-frames:v", "1", "-f", "rawvideo", "-pix_fmt", "rgb24", "-").stdout
    return np.frombuffer(raw, np.uint8).reshape(1920, 1080, 3).astype(int)


@unittest.skipUnless((PG_BIN / "initdb").is_file() and BLENDER.is_file(), "needs postgresql@17 and Blender")
class EndToEnd(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="fph-e2e-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        pg_port, api_port = free_port(), free_port()
        env = {k: v for k, v in os.environ.items() if not k.startswith(("TELEGRAM", "WORKER_", "NAS_"))}
        env.update(LC_ALL="en_US.UTF-8")
        data = self.tmp / "pg"
        subprocess.run([PG_BIN / "initdb", "-D", data, "-U", "fph", "--auth=trust", "-E", "UTF8"], env=env, check=True, capture_output=True)
        subprocess.run([PG_BIN / "pg_ctl", "-D", data, "-l", self.tmp / "pg.log", "-w", "-o", f"-p {pg_port} -h 127.0.0.1 -k ''", "start"],
                       env=env, check=True, capture_output=True)
        self.addCleanup(subprocess.run, [PG_BIN / "pg_ctl", "-D", data, "-m", "immediate", "stop"], capture_output=True)

        self.db_url = f"postgresql://fph@127.0.0.1:{pg_port}/postgres"
        self.url = f"http://127.0.0.1:{api_port}"
        self.api_log = self.tmp / "api.log"
        env.update(DATABASE_URL=self.db_url, WORKER_TOKEN=TOKEN, WORKER_HOST="test-vm", MEDIA_URL="http://127.0.0.1:9",
                   WORKER_KINDS="render:1,video_qa:1",  # even when named here, render must not run on the server
                   MIGRATIONS_DIR=str(REPO / "database/migrations"), WORK_DIR=str(self.tmp / "vm-work"))
        self.env = env
        with self.api_log.open("w") as log:
            server = subprocess.Popen([sys.executable, "-m", "uvicorn", "app:app", "--host", "127.0.0.1", "--port", str(api_port)],
                                      cwd=BACKEND, env=env, stdout=log, stderr=subprocess.STDOUT)
        self.addCleanup(server.wait, 20)
        self.addCleanup(server.terminate)
        for _ in range(100):
            try:
                urllib.request.urlopen(self.url + "/health", timeout=2)
                return
            except OSError:
                time.sleep(0.2)
        self.fail("API did not start:\n" + self.api_log.read_text()[-2000:])

    def call(self, method, path, body=None, token=TOKEN):
        req = urllib.request.Request(self.url + path, json.dumps(body).encode() if body else None, method=method,
                                     headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=30) as r:
            return json.load(r)

    def renderer(self, work):
        """Environment for the renderer, with a stand-in for the CLI bridge that answers every request with the same design."""
        class Bridge(http.server.BaseHTTPRequestHandler):
            def do_POST(self):
                self.rfile.read(int(self.headers["Content-Length"]))
                box = {"shape": "box", "at": [0, 0, 2], "size": [3, 3, 3], "color": "secondary", "motion": "spin"}
                design = {"scenes": [{"scene": n, "shows": "a box", "floor": True, "objects": [box]} for n in (1, 2, 3)]}
                body = json.dumps({"text": json.dumps(design), "usage": {"input_tokens": 7, "output_tokens": 3, "provider": "agy-cli", "model": "x"}}).encode()
                self.send_response(200)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *a):
                pass

        bridge = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Bridge)
        threading.Thread(target=bridge.serve_forever, daemon=True).start()
        self.addCleanup(bridge.shutdown)
        return {**self.env, "WORKER_URL": self.url, "WORKER_TOKEN": TOKEN, "WORK_DIR": str(work), "WORKER_NAME": "e2e-blender",
                "CLI_BRIDGE_URL": f"http://127.0.0.1:{bridge.server_port}", "RENDER_ENCODER": "libx264"}

    def seed(self, chapter_of=None):
        import psycopg
        from psycopg.types.json import Jsonb
        from production import save_artifact

        src = self.tmp / "src"
        src.mkdir()
        sr = 48000
        words, board = [], {"scenes": []}
        voice = np.zeros(int(AUDIO_S * sr), dtype="float32")
        for n, (text, at, keys) in enumerate(SCENES, 1):
            board["scenes"].append({"scene": n, "narration": text, "highlight_words": keys})
            for i, w in enumerate(text.split()):
                s = round(at + 0.45 * i, 2)
                words.append({"w": w, "s": s, "e": round(s + 0.38, 2)})
                t = np.arange(int(0.38 * sr)) / sr
                voice[int(s * sr):int(s * sr) + len(t)] = 0.25 * np.sin(2 * np.pi * 1000 * t)  # a tone per spoken word
        sf.write(src / "narration.wav", voice, sr)
        ffmpeg("-f", "lavfi", "-i", "sine=f=220:r=48000:d=30", "-af", "volume=2", src / "music.wav")
        ffmpeg("-f", "lavfi", "-i", "sine=f=4000:r=48000:d=0.25", src / "blip.wav")
        if chapter_of:  # an episode instead of a Short
            for sc, n in zip(board["scenes"], chapter_of):
                sc["chapter"] = n
            board["chapters"] = [{"title": f"Part {n}", "question": "Why?", "model": "A lighthouse"} for n in range(max(chapter_of) + 1)]
        pid = "P-2026-12-0001"
        with psycopg.connect(self.db_url) as c:
            topic = c.execute("INSERT INTO topics (channel_id, title, normalized) VALUES ('CH03','Sample','sample') RETURNING id").fetchone()[0]
            # style pinned: the overlay check looks for vox-explainer's yellow accent
            c.execute("INSERT INTO productions (id, channel_id, topic_id, format, template, status, storage_path, style) "
                      "VALUES (%s,'CH03',%s,%s,'sample','rendering',%s,'vox-explainer')", (pid, topic, "long-16x9" if chapter_of else "short-9x16", str(self.tmp / "vm-work" / pid)))

            def save(kind, name, data, meta=None):
                save_artifact(c, pid, kind, name, data, meta)

            save("storyboard", "storyboard-v{v}.json", board)
            save("words", "words-v{v}.json", words)
            save("srt", "captions-v{v}.srt", "1\n00:00:00,300 --> 00:00:02,000\nThis probe\n")
            save("narration", "narration-v{v}.wav", (src / "narration.wav").read_bytes(), {"duration_s": AUDIO_S})
            save("music", "music-v{v}.wav", (src / "music.wav").read_bytes())
            save("sfx_blip", "blip-v{v}.wav", (src / "blip.wav").read_bytes())
            save("sfx_cues", "sfx-v{v}.json", [{"at_s": 19.0, "kind": "sfx_blip", "gain_db": 0}])
        return pid

    def row(self, sql, *args):
        import psycopg
        with psycopg.connect(self.db_url) as c:
            return c.execute(sql, args).fetchone()

    def test_sample_project_goes_from_queue_to_passed_qa(self):
        pid = self.seed()
        self.call("POST", "/pipeline/feed")
        job_id, status = self.row("SELECT id, status FROM jobs WHERE kind='render'")
        self.assertEqual(status, "queued", "no runner of the server may claim a render")
        with self.assertRaises(urllib.error.HTTPError) as wrong:
            self.call("POST", "/remote/claim", {"worker": "x"}, token="wrong")
        self.assertEqual(wrong.exception.code, 401)

        work = self.tmp / "render-work"
        env = self.renderer(work)
        started = time.time()
        run = subprocess.run([sys.executable, str(HERE / "render_worker.py"), "--once"], env=env, capture_output=True, text=True, timeout=3600)
        took = time.time() - started
        self.assertEqual(run.returncode, 0, run.stderr[-3000:])

        status, error, result = self.row("SELECT status, error, result FROM jobs WHERE id=%s", job_id)
        self.assertEqual(status, "done", error)
        path, sha = self.row("SELECT path, sha256 FROM artifacts WHERE production_id=%s AND kind='render'", pid)
        mp4 = Path(path)
        self.assertEqual({hashlib.sha256(mp4.read_bytes()).hexdigest(), sha}, {result["sha256"]})
        self.assertEqual([p.name for p in work.iterdir()], ["drawn"], "only the finished frames are kept, for a new sound mix")
        if os.environ.get("E2E_KEEP"):
            shutil.copy(mp4, Path(os.environ["E2E_KEEP"]) / "e2e-sample.mp4")
        beats = self.api_log.read_text().count(f"/remote/jobs/{job_id}/heartbeat")
        self.assertGreaterEqual(beats, 1 + int((took - 10) // 20), f"heartbeats over {took:.0f} s")

        probe = json.loads(subprocess.run(["ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", str(mp4)],
                                          capture_output=True, check=True).stdout)
        video = next(s for s in probe["streams"] if s["codec_type"] == "video")
        self.assertEqual((video["codec_name"], video["width"], video["height"], video["r_frame_rate"]), ("h264", 1080, 1920, "30/1"))
        self.assertAlmostEqual(float(probe["format"]["duration"]), 20.0, delta=0.1)
        # -maxrate 8M with a 16M buffer: the average may exceed 8M by at most one buffer spread over the clip
        self.assertLessEqual(int(video["bit_rate"]), 8_000_000 + 16_000_000 / 20)
        ebur = ffmpeg("-nostats", "-i", mp4, "-af", "ebur128=peak=true", "-f", "null", "-").stderr.decode()
        lufs = float(re.findall(r"I:\s+(-?[\d.]+) LUFS", ebur)[-1])
        peak = float(re.findall(r"Peak:\s+(-?[\d.]+) dBFS", ebur)[-1])
        self.assertAlmostEqual(lufs, -14, delta=1.0)
        self.assertLessEqual(peak, -1.5)

        ducking = level(mp4, 220, 6.3, 1.5) - level(mp4, 220, 13.5, 2.5)  # music in a pause minus music under speech
        self.assertGreater(ducking, 6, "music is ducked under narration")
        self.assertGreater(level(mp4, 4000, 19.0, 0.2) - level(mp4, 4000, 18.6, 0.2), 20, "SFX at its cue time")

        counter = frame(mp4, 10.8)[350:850]  # the count-up for "24" (spoken at 9.35 s), accent #ffd23f
        yellow = (counter[..., 0] > 200) & (counter[..., 1] > 170) & (counter[..., 2] < 130)
        self.assertGreater(yellow.sum(), 3000, "Blender overlay is composited")
        captions = frame(mp4, 8.5)[1380:1510]
        self.assertGreater((captions.min(axis=2) > 220).sum(), 500, "captions are burned in")
        print(f"\nworker {took:.0f} s, {result['mb']} MB, {lufs} LUFS, {peak} dBTP, ducking {ducking:.1f} dB, {beats} heartbeats")

        for _ in range(240):  # the VM's own media QA picks the upload up
            production = self.row("SELECT status FROM productions WHERE id=%s", pid)[0]
            if production != "video_qa":
                break
            self.call("POST", "/pipeline/feed")
            time.sleep(1)
        self.assertEqual(production, "metadata", self.row("SELECT checks FROM qa_reports WHERE production_id=%s", pid))
        with self.assertRaises(urllib.error.HTTPError) as late:
            self.call("POST", f"/remote/jobs/{job_id}/heartbeat", {"worker": "e2e-blender"})
        self.assertEqual(late.exception.code, 409)

    def test_episode_is_drawn_chapter_by_chapter_in_16_9(self):
        pid = self.seed(chapter_of=(0, 1, 1))
        self.call("POST", "/pipeline/feed")
        work = self.tmp / "render-work"
        env = self.renderer(work)
        run = subprocess.run([sys.executable, str(HERE / "render_worker.py"), "--once"], env=env, capture_output=True, text=True, timeout=3600)
        self.assertEqual(run.returncode, 0, run.stderr[-3000:])
        status, error = self.row("SELECT status, error FROM jobs WHERE kind='render'")
        self.assertEqual(status, "done", f"{error}\n{run.stderr[-3000:]}")
        mp4 = Path(self.row("SELECT path FROM artifacts WHERE production_id=%s AND kind='render'", pid)[0])
        if os.environ.get("E2E_KEEP"):
            shutil.copy(mp4, Path(os.environ["E2E_KEEP"]) / "e2e-episode.mp4")
        self.assertFalse(list(work.glob("chapters/*")), "finished chapters are cleared after a verified upload")
        probe = json.loads(subprocess.run(["ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", str(mp4)], capture_output=True, check=True).stdout)
        video = next(x for x in probe["streams"] if x["codec_type"] == "video")
        self.assertEqual((video["width"], video["height"]), (1920, 1080))
        self.assertAlmostEqual(float(probe["format"]["duration"]), 20.0, delta=0.1)
        ebur = ffmpeg("-nostats", "-i", mp4, "-af", "ebur128=peak=true", "-f", "null", "-").stderr.decode()
        self.assertAlmostEqual(float(re.findall(r"I:\s+(-?[\d.]+) LUFS", ebur)[-1]), -14, delta=1.0)
        for _ in range(240):
            production = self.row("SELECT status FROM productions WHERE id=%s", pid)[0]
            if production != "video_qa":
                break
            self.call("POST", "/pipeline/feed")
            time.sleep(1)
        self.assertEqual(production, "metadata", self.row("SELECT checks FROM qa_reports WHERE production_id=%s", pid))


if __name__ == "__main__":
    unittest.main()
