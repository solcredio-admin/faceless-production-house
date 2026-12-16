"""The five acceptance tests, on this Mac only. See docs/ACCEPTANCE.md for what is real and what stands in.

    cd worker/mac && ../../.venv/bin/python -m unittest -v test_acceptance      # about 15 minutes

Real: Postgres (throwaway), the VM API with its feeder, job queue and stage code, ffmpeg, Blender, the Mac worker.
Stand-ins (local, no network leaves this machine): the LLM, Wikipedia, Pixabay, the NAS media server,
Kokoro (tones) and Whisper (timings of those tones). So these test the plumbing, not writing or speech quality.
"""
import hashlib, json, os, random, re, shutil, signal, subprocess, sys, tempfile, threading, time, unittest, urllib.parse, urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from test_e2e import BLENDER, HERE, PG_BIN, REPO, BACKEND, TOKEN, ffmpeg, free_port

sys.path.insert(0, str(REPO / "scripts"))

STUBS = {
    "sitecustomize.py": '''
import os, urllib.error, urllib.parse, urllib.request
_real = urllib.request.urlopen
def _local(req, *a, **k):
    url = req if isinstance(req, str) else req.full_url
    u = urllib.parse.urlsplit(url)
    if u.hostname != "127.0.0.1":
        if u.hostname not in ("en.wikipedia.org", "pixabay.com", "cdn.pixabay.com"):
            raise urllib.error.URLError("no outside network in this test: " + str(u.hostname))
        new = os.environ["FAKE_URL"] + "/" + u.hostname + u.path + ("?" + u.query if u.query else "")
        req = new if isinstance(req, str) else urllib.request.Request(new, req.data, dict(req.header_items()))
    return _real(req, *a, **k)
urllib.request.urlopen = _local
''',
    "kokoro_onnx.py": '''
import json, math, os, zlib
import numpy as np
SR = 24000
class Kokoro:
    def __init__(self, *a): self.words, self.n = [], 0
    def create(self, text, voice=None, speed=1.0, lang=None):
        if self.n: self.n += int(0.15 * SR)
        parts = []
        for w in text.split():
            tone, gap = int((0.18 + 0.02 * len(w)) / speed * SR) + zlib.crc32(w.encode()) % 700, int(0.05 * SR)  # so no two scripts share a length
            start = self.n + sum(map(len, parts))
            self.words.append([w, start / SR, (start + tone) / SR])
            parts += [(0.3 * np.sin(2 * np.pi * 440 * np.arange(tone) / SR)).astype("float32"), np.zeros(gap, "float32")]
        audio = np.concatenate(parts)
        self.n += len(audio)
        with open(os.path.join(os.environ["FAKE_SPEECH"], f"{math.ceil(self.n / 1.5)}.json"), "w") as f:
            json.dump(self.words, f)
        return audio, SR
''',
    "faster_whisper.py": '''
import json, os
from types import SimpleNamespace as NS
class WhisperModel:
    def __init__(self, *a, **k): pass
    def transcribe(self, audio, **k):
        with open(os.path.join(os.environ["FAKE_SPEECH"], f"{len(audio) - 16000}.json")) as f:
            words = [NS(word=w, start=s, end=e) for w, s, e in json.load(f)]
        return [NS(words=words)], None
''',
}


def made_up(seed, n):
    rng = random.Random(seed)  # wide letter choice, so different videos pass the real repetition check
    return ["".join(rng.choice("bcdfghjklmnpqrstvwxz") + rng.choice("aeiouy") + rng.choice("bcdfghjklmnpqrstvwxz") for _ in range(2)) for _ in range(n)]


def facts(article):
    w = made_up(article, 100)
    out = [f"The {w[0]} {w[1]} covers 24 {w[2]} of {w[3]} {w[4]}."]
    return out + [f"The {' '.join(w[i:i + 9])}." for i in range(5, 95, 9)]


def reply_to(messages):
    """The stand-in model: titles, footage queries, edit decisions, or a script made of the fact sheet's lines."""
    system, user = messages[0]["content"], messages[1]["content"]
    if user.startswith('{"words"'):
        data = json.loads(user)
        words, scenes, first = data["words"], [], 0
        for i, word, *_ in words:
            if re.search(r"[.!?]$", word) or i == len(words) - 1:
                digits = [j for j in range(first, i + 1) if words[j][1].isdigit()]
                scenes.append({"first_word": first, "last_word": i, "visual": "stock" if not scenes else "branded",
                               "footage_queries": ["river water"], "asset_id": "", "transition": data["style"]["transitions"][0],
                               "word_pops": [], "count_ups": digits[:1] if len(scenes) == 1 else [], "callouts": [], "sfx": [], "vfx": []})
                first = i + 1
        return json.dumps({"music_mood": "curious", "scenes": scenes})
    if "titles" in system:
        return "A river that moved a city\nTwenty four seasons of work\nHow the builders did it"
    if "stock footage" in system:
        return "\n".join(f"{n}. river water flowing" for n in range(1, 20))
    lines = [line[2:] for line in user.splitlines() if line.startswith("- The ")]
    return "Where did the river go? " + " ".join(lines[:4])


class Fake(BaseHTTPRequestHandler):
    root = None  # the VM's work folder, set by the harness

    def log_message(self, *a):
        pass

    def send(self, body, status=200, kind="application/json"):
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        text = reply_to(body["messages"])
        self.send(json.dumps({"choices": [{"message": {"content": text}}], "usage": {"prompt_tokens": 1, "completion_tokens": 1}}).encode())

    def do_GET(self):
        url = urllib.parse.urlsplit(self.path)
        query = dict(urllib.parse.parse_qsl(url.query))
        if url.path.startswith("/en.wikipedia.org"):
            return self.send(json.dumps({"query": {"pages": [{"extract": " ".join(facts(query["titles"]))}]}}).encode())
        if url.path.startswith("/pixabay.com"):
            hits = [{"id": n, "duration": 20, "tags": query["q"], "user": "stand-in", "pageURL": "local",
                     "videos": {"medium": {"url": f"https://cdn.pixabay.com/{n}.mp4", "width": 1920, "height": 1080}}} for n in range(1, 9)]
            return self.send(json.dumps({"hits": hits}).encode())
        if url.path.startswith("/cdn.pixabay.com"):
            return self.send((self.root.parent / "footage.mp4").read_bytes(), kind="video/mp4")
        if url.path.startswith("/media/"):
            _, _, pid, rel = url.path.split("/", 3)
            found = list(self.root.glob(f"projects/*/*/{pid}/{rel}"))
            if not found:
                return self.send(b"", 404)
            data = found[0].read_bytes()
            m = re.match(r"bytes=(\d+)-(\d+)", self.headers.get("Range") or "")
            return self.send(data[int(m[1]):int(m[2]) + 1] if m else data, 206 if m else 200, "video/mp4")
        self.send(b"", 404)


@unittest.skipUnless((PG_BIN / "initdb").is_file() and BLENDER.is_file(), "needs postgresql@17 and Blender")
class Harness(unittest.TestCase):
    remote, kinds, env_extra = "", "", {}
    channels = ("CH03",)
    topics = 1

    @classmethod
    def setUpClass(cls):
        if cls is Harness:
            raise unittest.SkipTest("base class")
        import psycopg
        cls.tmp = Path(tempfile.mkdtemp(prefix="fph-accept-"))
        cls.addClassCleanup(shutil.rmtree, cls.tmp, True)
        stubs, speech, cls.work = cls.tmp / "stubs", cls.tmp / "speech", cls.tmp / "vm-work"
        for d in (stubs, speech, cls.work):
            d.mkdir()
        for name, source in STUBS.items():
            (stubs / name).write_text(source)
        ffmpeg("-f", "lavfi", "-i", "gradients=s=1280x720:c0=0x14284a:c1=0x2a5a8a:speed=0.1:d=6:r=30", "-vf", "noise=alls=12:allf=t",
               "-pix_fmt", "yuv420p", cls.tmp / "footage.mp4")
        fake = ThreadingHTTPServer(("127.0.0.1", 0), type("F", (Fake,), {"root": cls.work}))
        threading.Thread(target=fake.serve_forever, daemon=True).start()
        cls.addClassCleanup(fake.shutdown)
        fake_url = f"http://127.0.0.1:{fake.server_port}"

        env = {k: v for k, v in os.environ.items() if not k.startswith(("TELEGRAM", "WORKER_", "NAS_", "ANTHROPIC", "PIXABAY"))}
        env.update(LC_ALL="en_US.UTF-8")
        data, pg_port, api_port = cls.tmp / "pg", free_port(), free_port()
        subprocess.run([PG_BIN / "initdb", "-D", data, "-U", "fph", "--auth=trust", "-E", "UTF8"], env=env, check=True, capture_output=True)
        subprocess.run([PG_BIN / "pg_ctl", "-D", data, "-l", cls.tmp / "pg.log", "-w", "-o", f"-p {pg_port} -h 127.0.0.1 -k ''", "start"],
                       env=env, check=True, capture_output=True)
        cls.addClassCleanup(subprocess.run, [PG_BIN / "pg_ctl", "-D", data, "-m", "immediate", "stop"], capture_output=True)
        cls.db_url, cls.url = f"postgresql://fph@127.0.0.1:{pg_port}/postgres", f"http://127.0.0.1:{api_port}"
        env.update(DATABASE_URL=cls.db_url, WORKER_TOKEN=TOKEN, WORKER_HOST="test-vm", MEDIA_URL=fake_url, FAKE_URL=fake_url,
                   FAKE_SPEECH=str(speech), PYTHONPATH=str(stubs), PIXABAY_API_KEY="stand-in",
                   MIGRATIONS_DIR=str(REPO / "database/migrations"), WORK_DIR=str(cls.work),
                   WORKER_KINDS="start_production:1,script:1,storyboard:1,tts+subtitles:1,assets:1,animate:1,render:1,"
                                "video_qa+metadata+bot_review:1,playback_check:1,schedule+publish+verify:1", **cls.env_extra)
        cls.env, cls.api_log = env, cls.tmp / "api.log"
        with cls.api_log.open("w") as log:
            server = subprocess.Popen([sys.executable, "-m", "uvicorn", "app:app", "--host", "127.0.0.1", "--port", str(api_port)],
                                      cwd=BACKEND, env=env, stdout=log, stderr=subprocess.STDOUT)
        cls.addClassCleanup(server.wait, 30)
        cls.addClassCleanup(server.terminate)
        for _ in range(150):
            try:
                urllib.request.urlopen(cls.url + "/health", timeout=2)
                break
            except OSError:
                time.sleep(0.2)
        with psycopg.connect(cls.db_url) as c:
            c.execute("UPDATE channels SET status='paused'")
            if not cls.remote:  # the "Mac renderer" switch: on unless switched off
                c.execute("INSERT INTO settings (key, value) VALUES ('mac_render', '{\"enabled\": false}')")
            c.execute("UPDATE settings SET value = value || %s::jsonb WHERE key='content'", (json.dumps(
                {"short": {"min_words": 30, "max_words": 90, "target_words": 55}, "edit_decisions": True, "edit_llm": "writer"}),))
            c.execute("UPDATE settings SET value = value || '{\"enabled\": false}' WHERE key='review_bot'")
            c.execute("UPDATE settings SET value = jsonb_set(value, '{writer,base_url}', to_jsonb(%s::text)) WHERE key='llm'", (fake_url + "/v1",))
            for ch in cls.channels:
                for n in range(cls.topics):
                    title = f"{made_up(f'{ch}{n}', 2)[0].title()} {made_up(f'{ch}{n}', 2)[1].title()}"
                    c.execute("INSERT INTO topics (channel_id, title, normalized, status, score, score_breakdown, qa) "
                              "VALUES (%s,%s,%s,'candidate',99,%s,'{\"passed\": true}')",
                              (ch, title, title.lower(), json.dumps({"article": title})))
                c.execute("UPDATE channels SET status='active', strategy = strategy || %s::jsonb WHERE id=%s", (json.dumps(
                    {"qa": {"min_words": 30, "max_words": 90, "max_hook_words": 25, "min_specificity": 0}, "style": "vox-explainer"}), ch))

    def rows(self, sql, *args):
        import psycopg
        with psycopg.connect(self.db_url) as c:
            return c.execute(sql, args).fetchall()

    def call(self, method, path, body=None):
        req = urllib.request.Request(self.url + path, json.dumps(body).encode() if body is not None else None, method=method,
                                     headers={"Authorization": f"Bearer {TOKEN}", "Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=60) as r:
            return json.load(r)

    def run_until(self, done, minutes, what):
        end = time.time() + minutes * 60
        while time.time() < end:
            dead = self.rows("SELECT kind, error FROM jobs WHERE status='dead'")
            self.assertFalse(dead, f"{what}: a job died")
            if done():
                return
            self.call("POST", "/pipeline/feed", {})
            time.sleep(2)
        self.fail(f"{what}: timed out\n{self.rows('SELECT kind, status, error FROM jobs ORDER BY id')}\n{self.api_log.read_text()[-3000:]}")

    def statuses(self):
        return [s for (s,) in self.rows("SELECT status FROM productions ORDER BY id")]

    def mac_env(self):
        nas = self.tmp / "nas"
        nas.mkdir(exist_ok=True)
        return {**self.env, "WORKER_URL": self.url, "NAS_STAGING_DIR": str(nas), "WORK_DIR": str(self.tmp / "mac-work"),
                "WORKER_NAME": "accept-mac", "PYTHONPATH": "", "STAGING_IS_LOCAL": "0",
                "RENDER_ENCODER": "libx264"}  # not this Mac's own .env

    def mac_render(self):
        run = subprocess.run([sys.executable, str(HERE / "render_worker.py"), "--once"], env=self.mac_env(), capture_output=True,
                             text=True, timeout=1800)
        self.assertEqual(run.returncode, 0, run.stderr[-3000:])

    def queued_render(self):
        return bool(self.rows("SELECT 1 FROM jobs WHERE kind='render' AND status='queued'"))


class A_MacPathThenRevision(Harness):
    remote, env_extra = "render", {"REMOTE_FALLBACK_MIN": "0", "SERVER_RENDERS_BESIDE_MAC": "0"}

    def test_1_script_to_review_on_the_mac(self):
        self.run_until(self.queued_render, 5, "up to the render")
        self.mac_render()
        self.run_until(lambda: self.statuses() == ["awaiting_review"], 5, "after the render")
        kinds = [k for (k,) in self.rows("SELECT kind FROM jobs WHERE status='done' ORDER BY id")]
        for stage in ("script", "storyboard", "tts", "subtitles", "assets", "animate", "render", "video_qa", "metadata", "playback_check"):
            self.assertIn(stage, kinds)
        worker, = self.rows("SELECT worker FROM jobs WHERE kind='render'")[0]
        self.assertEqual(worker, "accept-mac")
        passed, checks = self.rows("SELECT passed, checks FROM qa_reports ORDER BY id DESC LIMIT 1")[0]
        self.assertTrue(passed, checks)
        m = checks["measurements"]
        print(f"\n  test 1: {m['duration_s']} s, {m['width']}x{m['height']}, {m['lufs']} LUFS, rendered by {worker}")

    def test_3_moving_a_count_up_reruns_only_motion_and_composite(self):
        (pid,), = self.rows("SELECT id FROM productions")
        versions = lambda: dict(self.rows("SELECT kind, max(version) FROM artifacts WHERE kind<>'version' GROUP BY kind"))
        before = versions()
        original = self.rows("SELECT sha256 FROM artifacts WHERE kind='render' ORDER BY version DESC LIMIT 1")[0][0]
        board = json.loads(Path(self.rows("SELECT path FROM artifacts WHERE kind='storyboard' ORDER BY version DESC LIMIT 1")[0][0]).read_text())
        old = next(c["at_s"] for s in board["scenes"] for c in s["motion"]["count_ups"])
        new = round(old + 1.0, 1)
        last_job = self.rows("SELECT max(id) FROM jobs")[0][0]
        fph = subprocess.run([str(REPO / "bin" / "fph"), "revise", pid, f"move the count-up to {new}s", "--yes"],
                             env={**os.environ, "WORKER_URL": self.url, "WORKER_TOKEN": TOKEN}, capture_output=True, text=True, timeout=60)
        self.assertEqual(fph.returncode, 0, fph.stdout + fph.stderr)
        self.run_until(self.queued_render, 3, "revision up to the render")
        self.mac_render()
        self.run_until(lambda: self.statuses() == ["awaiting_review"], 5, "revision after the render")

        ran = self.rows("SELECT kind, coalesce(result->>'skipped','') FROM jobs WHERE id>%s AND status='done' ORDER BY id", last_job)
        worked = [k for k, skipped in ran if not skipped]
        self.assertEqual(worked, ["animate", "render", "video_qa", "playback_check"], ran)
        self.assertIn(("metadata", "inputs unchanged"), ran)
        changed = {k for k, v in versions().items() if v != before.get(k)}
        self.assertEqual(changed, {"storyboard", "motion", "render", "thumbnail"})
        moved = json.loads(Path(self.rows("SELECT path FROM artifacts WHERE kind='storyboard' ORDER BY version DESC LIMIT 1")[0][0]).read_text())
        self.assertEqual([c["at_s"] for s in moved["scenes"] for c in s["motion"]["count_ups"]], [new])
        self.assertEqual(self.rows("SELECT count(*) FROM events WHERE action='revision'")[0][0], 1)
        print(f"\n  test 3: count-up {old} s -> {new} s; ran {worked}; skipped metadata; changed {sorted(changed)}")

        self.call("POST", f"/projects/{pid}/revert", {"version": 1})
        self.run_until(lambda: self.statuses() == ["awaiting_review"], 5, "revert")
        restored = self.rows("SELECT sha256 FROM artifacts WHERE kind='render' ORDER BY version DESC LIMIT 1")[0][0]
        self.assertEqual(restored, original)
        print("  test 3: revert to v1 brought back the original render byte for byte")


class B_MacGoesOffline(Harness):
    remote, env_extra = "render", {"REMOTE_FALLBACK_MIN": "0.25", "SERVER_RENDERS_BESIDE_MAC": "0"}

    def test_2_vm_takes_over_the_render(self):
        import psycopg
        with psycopg.connect(self.db_url) as c:  # stock footage: a Blender video cannot be drawn by the server
            c.execute("UPDATE settings SET value = value || '{\"visuals\": \"stock\"}' WHERE key='render'")
        mac = subprocess.Popen([sys.executable, str(HERE / "render_worker.py")], env=self.mac_env(), stdout=subprocess.DEVNULL,
                               stderr=subprocess.DEVNULL, start_new_session=True)
        self.addCleanup(lambda: mac.poll() is None and os.killpg(mac.pid, signal.SIGKILL))
        self.run_until(lambda: bool(self.rows("SELECT 1 FROM jobs WHERE kind='render' AND status='running' AND worker='accept-mac'")),
                       8, "the Mac takes the render")
        os.killpg(mac.pid, signal.SIGKILL)  # unplugged mid-render
        mac.wait()
        lost = time.time()
        self.run_until(lambda: self.statuses() == ["awaiting_review"], 10, "fallback")
        status, worker, attempts = self.rows("SELECT status, worker, attempts FROM jobs WHERE kind='render'")[0]
        self.assertEqual((status, worker, attempts), ("done", "test-vm-render-0", 2))  # the server's own render runner takes over
        self.assertIsNone(self.rows("SELECT style FROM productions")[0][0], "the fallback renderer credits no style")
        print(f"\n  test 2: Mac killed mid-render; {worker} finished it, in review {time.time() - lost:.0f} s after the kill")


class C_Batch(Harness):
    channels, topics = ("CH01", "CH03"), 5

    def test_5_ten_videos_published_dry_run(self):
        import psycopg
        with psycopg.connect(self.db_url) as c:
            c.execute("UPDATE platform_accounts SET enabled = (platform='dryrun')")
        started = time.time()
        self.run_until(lambda: self.statuses() == ["awaiting_review"] * 10, 30, "ten videos to review")
        made = time.time() - started
        for (pid,) in self.rows("SELECT id FROM productions ORDER BY id"):
            self.call("POST", f"/productions/{pid}/review", {"decision": "approve", "notes": "ok", "reviewer": "acceptance-test"})
        self.run_until(lambda: self.rows("SELECT count(*) FROM publications")[0][0] == 10, 5, "scheduling")
        slots = self.rows("SELECT platform_account_id, count(DISTINCT scheduled_for) FROM publications GROUP BY 1")
        self.assertEqual([n for _, n in slots], [5, 5], "every video has its own slot")
        with psycopg.connect(self.db_url) as c:  # test only: do not wait for the real publishing times
            c.execute("UPDATE publications SET scheduled_for = now()")
        self.run_until(lambda: self.rows("SELECT count(*) FROM publications WHERE status='published'")[0][0] == 10, 5, "publishing")
        platforms = self.rows("SELECT DISTINCT pa.platform, left(pu.external_video_id, 4) FROM publications pu "
                              "JOIN platform_accounts pa ON pa.id=pu.platform_account_id")
        self.assertEqual(platforms, [("dryrun", "dry-")])
        self.assertEqual(self.rows("SELECT count(*) FROM qa_reports WHERE passed")[0][0], 10)
        print(f"\n  test 5: 10 videos in review after {made / 60:.1f} min; 10 published to the dry-run adapter only")


class E_BlenderOnly(Harness):
    remote, env_extra = "render", {"REMOTE_FALLBACK_MIN": "0.5"}

    def test_6_no_stock_footage_and_only_the_mac_renders(self):
        import psycopg
        with psycopg.connect(self.db_url) as c:
            c.execute("UPDATE settings SET value = value || '{\"visuals\": \"blender\"}' WHERE key='render'")
            # a Mac heard from just now: that is what makes a production Blender rather than stock
            c.execute("INSERT INTO workers (name, kind, host, state, heartbeat_at) VALUES ('mac-render','render','a-mac','idle',now())")
        # the render worker asks the Claude CLI for the scene designs: a stand-in on PATH answers
        design = {"scenes": [{"scene": n, "shows": "a stack of coins", "floor": True, "objects": [
            {"shape": "cylinder", "at": [0, 0, 1], "size": [3, 3, 0.4], "color": "#f2c14e", "motion": "drop", "copies": 6, "step": [0, 0, 0.5]},
            {"shape": "sphere", "at": [0, 0, 6], "size": [2, 2, 2], "color": "accent", "motion": "bob"}]} for n in range(1, 30)]}
        fake = Path(tempfile.mkdtemp()) / "claude"
        fake.write_text(f"#!/bin/sh\ncat >/dev/null\ncat <<'END'\n{json.dumps({'structured_output': design})}\nEND\n")
        fake.chmod(0o755)
        path = os.environ["PATH"]
        os.environ["PATH"] = f"{fake.parent}{os.pathsep}{path}"
        self.addCleanup(os.environ.__setitem__, "PATH", path)

        def heard():   # the Mac keeps beating; a silent one is treated as away and the server redoes the video with stock
            with psycopg.connect(self.db_url) as c:
                c.execute("UPDATE workers SET heartbeat_at=now() WHERE name='mac-render'")

        self.run_until(lambda: heard() or self.queued_render(), 5, "up to the render")
        for _ in range(8):  # the server's own runners and fallback must leave it for the Mac
            heard()
            time.sleep(1)
        self.assertEqual(self.rows("SELECT status FROM jobs WHERE kind='render'"), [("queued",)])
        self.mac_render()
        self.run_until(lambda: self.statuses() == ["awaiting_review"], 5, "after the render")
        self.assertEqual(self.rows("SELECT count(*) FROM artifacts WHERE kind LIKE 'scene%%_video'")[0][0], 0)
        self.assertEqual(self.rows("SELECT count(*) FROM pixabay_cache")[0][0], 0)
        self.assertEqual(self.rows("SELECT count(*) FROM assets")[0][0], 0)
        self.assertTrue(self.rows("SELECT passed FROM qa_reports ORDER BY id DESC LIMIT 1")[0][0])
        print("\n  test 6: full Blender video passed media QA; no footage searched or stored")


class D_StyleDryRun(unittest.TestCase):
    def test_4_style_from_reference_on_a_local_clip(self):
        from test_style_from_reference import make_clip
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            clip, styles = tmp / "sample.mp4", tmp / "styles"
            make_clip(clip)
            shutil.copytree(REPO / "styles", styles)
            registry = (styles / "registry.json").read_text()
            run = subprocess.run([str(REPO / "bin" / "fph"), "style-from-reference", str(clip), "--id", "accept-draft"],
                                 env={**os.environ, "STYLES_DIR": str(styles)}, capture_output=True, text=True, timeout=600)
            self.assertEqual(run.returncode, 0, run.stderr[-3000:])
            draft = styles / "accept-draft"
            for name in ("style.json", "SKILL.md", "reference/analysis.md", "trends.md", "DRAFT"):
                self.assertTrue((draft / name).is_file(), name)
            self.assertEqual((styles / "registry.json").read_text(), registry, "a dry run registers nothing")
            self.assertFalse([p for p in draft.rglob("*") if p.suffix in (".mp4", ".wav", ".png", ".jpg")])
            self.assertFalse((REPO / "styles" / "accept-draft").exists())
            preview = Path(re.search(r"Preview: (\S+)", run.stdout)[1])
            self.assertGreater(preview.stat().st_size, 10_000)
            preview.unlink()
            print(f"\n  test 4: draft written, preview rendered, nothing registered")


if __name__ == "__main__":
    unittest.main()
