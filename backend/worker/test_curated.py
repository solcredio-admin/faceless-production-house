"""Curated workflow: pure checks, then the whole path with a real Postgres, ffmpeg and the real job queue.

Stand-ins: Whisper, Claude (the Mac worker itself is real), Telegram, the NAS (a folder) and the media server (a local HTTP server).
The end-to-end part needs postgresql@17 (PG_BIN) and ffmpeg, otherwise it is skipped. Set E2E_KEEP=<dir> to keep the MP4.
"""
from datetime import datetime, timezone
import hashlib, http.server, json, os, shutil, socket, subprocess, sys, tempfile, threading, time, unittest, urllib.error
from pathlib import Path
from unittest import mock

os.environ.setdefault("DATABASE_URL", "postgresql://localhost/fphouse")
os.environ.setdefault("WORKER_TOKEN", "test-token")

import analytics
import app
import curated
import curated_stages as stages
import handlers
import ops
import production
import remote
import render
import revise
import sandbox

PG_BIN = Path(os.environ.get("PG_BIN", "/opt/homebrew/opt/postgresql@17/bin"))
REPO = Path(__file__).resolve().parents[2]


def words(text, gap=None):
    out, t = [], 0.5
    for i, w in enumerate(text.split()):
        t += (gap or {}).get(i, 0)
        out.append({"w": w, "s": round(t, 2), "e": round(t + 0.35, 2), "p": 0.9})
        t += 0.45
    return out


class Pure(unittest.TestCase):
    W = words("We sold We sold 40 units to Acme today. It was great.")

    def reply(self, **change):
        return {"keep": [{"first": 2, "last": 11}], "hook": {"first": 9, "last": 11}, "emphasis": [4], "callouts": [{"first": 4, "last": 4}],
                "caption_style": "karaoke", "broll": [], **change}

    def test_review_stamps_point_at_the_spoken_word(self):
        w = [{"w": f"w{i}", "s": float(i), "e": i + 0.9} for i in range(20)]
        segs = [[0.0, 2.0], [10.0, 14.0]]   # rendered 0 to 2 s is source 0 to 2 s; rendered 2 to 6 s is source 10 to 14 s
        out = stages.locate_stamps("slow [0:01] and cut [0:03] here [9:00]", segs, w)
        self.assertEqual(out, 'slow [0:01, source word 1 "w1" at 1.0s] and cut [0:03, source word 11 "w11" at 11.0s] here [9:00]')

    def test_word_fixes_change_text_only(self):
        fixed = stages.fix_words(self.W, {"4": "forty", "5": "units \u2014 sold"})
        self.assertEqual((fixed[4]["w"], fixed[5]["w"]), ("forty", "units, sold"))
        self.assertEqual([(w["s"], w["e"]) for w in fixed], [(w["s"], w["e"]) for w in self.W])
        self.assertEqual(self.W[4]["w"], "40")  # the original list is untouched
        for bad in ({"99": "x"}, {"1": ""}, {"1": "<b>"}):
            with self.assertRaises(ValueError):
                stages.fix_words(self.W, bad)

    def test_claude_can_only_point_at_the_speakers_words(self):
        stages.check(self.reply(), self.W)
        for bad in ({"hook": {"first": 9, "last": 10}},                      # not a whole sentence
                    {"callouts": [{"first": 5, "last": 5}]},                 # "units" is neither a number nor a name
                    {"emphasis": [0]},                                       # a cut word
                    {"keep": [{"first": 2, "last": 99}]},
                    {"keep": [{"first": 2, "last": 8}, {"first": 5, "last": 11}]},
                    {"title": "new words"}):
            with self.assertRaises(ValueError, msg=bad):
                stages.check(self.reply(**bad), self.W)

    def test_false_start_is_found(self):
        w = words("The market is going. The market is going up fast. Buy nothing.")
        self.assertEqual(stages.false_starts(w), [[0, 3]])

    def test_timeline_cuts_words_and_long_silences(self):
        w = words("one two three four five", gap={3: 2.0})
        segments, new, total = stages.timeline(w, {1, 2, 3, 4}, [[w[2]["e"], w[3]["s"]]])
        self.assertEqual(len(segments), 2)
        self.assertGreaterEqual(segments[0][0], w[0]["e"])                   # never into the cut word
        self.assertLess(total, 2.5)
        self.assertEqual([new[i]["w"] for i in sorted(new)], ["two", "three", "four", "five"])

    def test_each_style_gets_a_valid_blender_plan_over_the_speaker(self):
        import motion_plan, style_registry
        said = words("We sold 40 units to Acme today. It was great.")
        board = {"duration_s": 6.0, "segments": [[0, 3.0], [4.0, 7.0]], "hook": {"text": "We sold 40 units to Acme today.", "start": said[0]["s"]},
                 "callouts": [{"text": "40", "start": 1.4}, {"text": "Acme", "start": 3.7}]}
        for style, (w, h) in [(s, size) for s in style_registry.find() for size in ((1080, 1920), (1920, 1080))]:
            plan = stages.motion_plan({"style_id": style, "board": board, "words": said, "render": {"width": w, "height": h}})
            self.assertEqual((plan["width"], plan["height"]), (w, h))
            self.assertLess(plan["layout"]["counter_y"], h)
            motion_plan.validate(plan)
            self.assertEqual((plan["counters"][0]["value"], plan["callouts"][0]["text"], len(plan["scenes"])), (40, "ACME", 2), style)
            self.assertEqual(len(plan["text"][0]["words"]), 7)
            self.assertLess(plan["layout"]["hook_y"], 500)

    def test_sound_effects_follow_the_edit(self):
        said = words("We sold 40 units to Acme today. It was great.")
        board = {"duration_s": 6.0, "segments": [[0, 3.0], [4.0, 7.0]], "hook": {"text": "We sold 40 units to Acme today.", "start": said[0]["s"]},
                 "callouts": [{"text": "40", "start": 1.4}, {"text": "Acme", "start": 3.7}]}
        inputs = {"style_id": "flat-2d", "board": board, "words": said, "render": {"width": 1080, "height": 1920}}
        cues = stages.sfx_cues(inputs)
        self.assertEqual(cues[0][0], "sfx_hit")
        self.assertEqual(sorted(k for k, _ in cues), ["sfx_hit", "sfx_pop", "sfx_pop", "sfx_whoosh"])
        self.assertTrue(all(0 <= t < 6.0 for _, t in cues))
        self.assertEqual(stages.sfx_cues({**inputs, "render": {**inputs["render"], "sfx": False}}), [])

    def test_names_are_safe(self):
        self.assertEqual(curated.safe_name("../../etc/My Clip?.MP4"), "My Clip_.mp4")

    def test_bot_never_sees_curated(self):
        sql = next(s for k, s in app.STAGES if k == "bot_review")
        self.assertIn("p.source='auto'", sql)
        with mock.patch.object(stages, "source_of", return_value="video"), mock.patch("review_bot.review") as bot:
            self.assertEqual(handlers.REGISTRY["bot_review"]({"production_id": "P-1"})["decision"], "skipped")
        bot.assert_not_called()


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@unittest.skipUnless((PG_BIN / "initdb").is_file() and shutil.which("ffmpeg"), "needs postgresql@17 and ffmpeg")  # the Mac render also needs Blender
class EndToEnd(unittest.TestCase):
    SAID = ("Today we sold. Today we sold 40 units to Acme in one afternoon. That is more than all of last week. "
            "Here is the one change that did it. We answered every message within five minutes.")

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="fph-curated-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        port, data = free_port(), self.tmp / "pg"
        env = {**os.environ, "LC_ALL": "en_US.UTF-8"}
        subprocess.run([PG_BIN / "initdb", "-D", data, "-U", "fph", "--auth=trust", "-E", "UTF8"], env=env, check=True, capture_output=True)
        subprocess.run([PG_BIN / "pg_ctl", "-D", data, "-l", self.tmp / "pg.log", "-w", "-o", f"-p {port} -h 127.0.0.1 -k ''", "start"],
                       env=env, check=True, capture_output=True)
        self.addCleanup(subprocess.run, [PG_BIN / "pg_ctl", "-D", data, "-m", "immediate", "stop"], capture_output=True)
        url = f"postgresql://fph@127.0.0.1:{port}/postgres"
        (self.tmp / "nas/inbox").mkdir(parents=True)
        self.alerts = []
        pool = app.ConnectionPool(url, min_size=1, max_size=4, open=True)
        self.addCleanup(pool.close)
        media = self.media()
        patches = [mock.patch.dict(os.environ, {"DATABASE_URL": url, "SANDBOX_INLINE": "1", "PIXABAY_API_KEY": ""}),
                   mock.patch.object(app, "pool", pool), mock.patch.object(app, "MIGRATIONS", REPO / "database/migrations"),
                   mock.patch.object(app, "telegram", self.alerts.append), mock.patch.object(render, "telegram", self.alerts.append),
                   mock.patch.object(render, "MEDIA", media),
                   mock.patch.object(production, "WORK", self.tmp / "work"), mock.patch.object(curated, "WORK", self.tmp / "work"),
                   mock.patch.object(stages, "WORK", self.tmp / "work"), mock.patch.object(curated, "ROOT", self.tmp / "nas"),
                   mock.patch.object(sandbox, "DIR", self.tmp / "work/sandbox"),
                   mock.patch.object(stages, "whisper", lambda wav: {"language": "en", "words": words(self.SAID), "low_confidence": []})]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)
        app.migrate()
        self.db = pool.connection

    def media(self):
        tmp = self

        class Media(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                _, _, pid, folder, name = self.path.split("/")
                data = next((tmp.tmp / "work/projects").glob(f"*/*/{pid}/{folder}/{name}")).read_bytes()
                self.send_response(206 if self.headers.get("Range") else 200)
                self.end_headers()
                self.wfile.write(data[:1024] if self.headers.get("Range") else data)

            def log_message(self, *a):
                pass

        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Media)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.shutdown)
        return f"http://127.0.0.1:{server.server_port}"

    # ---------- helpers ----------

    def one(self, sql, *args):
        with self.db() as c:
            row = c.execute(sql, args).fetchone()
        return row[0] if row else None

    def call(self, fn, *args):
        with self.db() as c:
            return fn(c, *args)

    def upload(self, name, data, drop_after=None):
        """Chunked upload; drop_after simulates a lost connection after that many chunks, then resumes."""
        sha = hashlib.sha256(data).hexdigest()
        with mock.patch.object(curated, "config", lambda c: {"max_mb": 1024, "chunk_mb": 1, "max_seconds": 600}):
            start = self.call(curated.create_upload, name, len(data), sha, "owner")
            offset, sent = start["offset"], 0
            while True:
                out = self.call(curated.add_chunk, start["id"], offset, data[offset:offset + start["chunk"]])
                offset, sent = out["offset"], sent + 1
                if out["status"] != "receiving":
                    return start["id"]
                if sent == drop_after:
                    again = self.call(curated.create_upload, name, len(data), sha, "owner")
                    self.assertEqual((again["id"], again["offset"]), (start["id"], offset))
                    with self.assertRaises(curated.Refused) as wrong:
                        self.call(curated.add_chunk, start["id"], 0, data[:10])
                    self.assertEqual(wrong.exception.extra["offset"], offset)

    def drain(self, skip=None, runner=None):
        """Feed and run local jobs until nothing moves (the Mac's jobs are left queued)."""
        local = "ingest+transcribe+detect+curated_storyboard+assets+render+video_qa+metadata+playback_check+bot_review+schedule+publish+verify"
        skipped = {skip} if runner or skip == "curated_storyboard" else {skip, "curated_storyboard"}  # the Mac's by default
        local = "+".join(k for k in local.split("+") if k not in skipped)
        with mock.patch.object(app, "ENABLED", set(local.split("+"))):
            for _ in range(60):
                app.feed_once()
                job = (runner or app.claim)("test", local)
                if not job:
                    return
                try:
                    app.finish(job, True, result=handlers.REGISTRY[job["kind"]](job["payload"]), worker="test")
                except Exception as e:
                    app.finish(job, False, error=str(e), worker="test")

    def video(self, seconds=60):
        path = self.tmp / "talk.mp4"
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", f"testsrc2=s=720x1280:r=30:d={seconds}",
                        "-f", "lavfi", "-i", f"sine=f=220:r=48000:d={seconds}", "-c:v", "libx264", "-preset", "ultrafast",
                        "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", str(path)], check=True)
        return path.read_bytes()

    def mac(self):
        """The real Mac worker against the real /remote API; only Claude is a stand-in."""
        import uvicorn
        from fastapi import FastAPI
        sys.path.insert(0, str(REPO / "worker/mac"))
        import render_worker
        api = FastAPI()
        api.include_router(remote.router(app.pool, app.auth, app.claim, app.finish, app.set_worker, app.mac_renders))
        port = free_port()
        server = uvicorn.Server(uvicorn.Config(api, host="127.0.0.1", port=port, log_level="error"))
        threading.Thread(target=server.run, daemon=True).start()
        self.addCleanup(setattr, server, "should_exit", True)
        while not server.started:
            time.sleep(0.05)
        (self.tmp / "staging").mkdir()  # the render below uses the real Blender
        return render_worker, render_worker.Api({"url": f"http://127.0.0.1:{port}", "token": os.environ["WORKER_TOKEN"], "name": "mac",
                                                 "host": "mac", "nas": self.tmp / "staging", "work": self.tmp / "mac", "encoder": "videotoolbox"})

    def storyboard(self, worker, api):
        """A rejected reply is retried with the reason; the second one is accepted."""
        said = words(self.SAID)
        good = {"keep": [{"first": 3, "last": len(said) - 1}], "hook": {"first": 3, "last": 12}, "emphasis": [7],
                "callouts": [{"first": 6, "last": 6}], "caption_style": "karaoke", "broll": [{"word": 15, "query": "busy phone screen"}]}
        asked = []

        def claude(client, model, messages, schema):
            asked.append(json.loads(messages[1]["content"]))
            reply = good if len(asked) > 1 else {**good, "emphasis": [0]}
            return json.dumps(reply), {"input_tokens": 10, "output_tokens": 5, "seconds": 1}

        with mock.patch.object(worker.claude_cli, "complete", claude):
            self.assertFalse(worker.step(api))
            self.assertTrue(worker.step(api))
        self.assertEqual(asked[0]["false_starts"], [[0, 2]])
        self.assertIn("emphasis points at a word that is not kept", asked[1]["previous_reply_rejected"])
        self.assertEqual(self.one("SELECT sum(input_tokens) FROM ai_usage WHERE task='curated_storyboard'"), 20)

    # ---------- the flow ----------

    def test_a_hung_job_is_taken_back_although_it_still_heartbeats(self):
        with self.db() as c:
            c.execute("INSERT INTO jobs (kind, payload, status, attempts, max_attempts, timeout_s, started_at, heartbeat_at) "
                      "VALUES ('render', '{}', 'running', 1, 2, 3600, now() - interval '30 minutes', now())")
            app.reap(c)
            self.assertEqual(c.execute("SELECT status FROM jobs").fetchone()[0], "running")
            c.execute("UPDATE jobs SET started_at=now() - interval '2 hours'")
            app.reap(c)
            self.assertEqual(c.execute("SELECT status FROM jobs").fetchone()[0], "queued")

    def test_loudness_and_black_footage_pass_media_qa(self):
        import render
        quiet = self.tmp / "quiet.wav"
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", "sine=f=220:r=24000:d=8", "-af", "volume=-12dB", str(quiet)], check=True)
        out = self.tmp / "mixed.m4a"
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(quiet), "-af", render.narration_filter(quiet, -14), "-c:a", "aac", str(out)], check=True)
        measured = subprocess.run(["ffmpeg", "-nostats", "-i", str(out), "-af", "ebur128=peak=true", "-f", "null", "-"], capture_output=True, text=True).stderr
        m = render.parse_qa({"streams": [], "format": {"duration": 8, "size": 1}}, measured, "", "")
        self.assertAlmostEqual(m["lufs"], -14, delta=1)
        self.assertLessEqual(m["true_peak_db"], -1.0)
        for colour, black in (("black", True), ("0x203060", False)):
            clip = self.tmp / f"{black}.mp4"
            subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", f"color=c={colour}:s=320x240:d=1", "-pix_fmt", "yuv420p", str(clip)], check=True)
            self.assertEqual(render.has_black(clip, 0.5), black)

    def test_server_takes_over_blender_work_when_the_mac_is_away(self):
        with self.db() as c:
            tid = c.execute("INSERT INTO topics (channel_id, title, normalized) VALUES ('CH01', 'mac fallback', 'mac fallback') RETURNING id").fetchone()[0]
            c.execute("INSERT INTO productions (id, channel_id, topic_id, format, template, storage_path, status, source, visuals) VALUES ('P-MAC', 'CH01', %s, 'short', 'explainer', '/tmp/p-mac', 'rendering', 'auto', 'blender')", (tid,))
            c.execute("INSERT INTO jobs (kind, payload, status) VALUES ('render', '{\"production_id\": \"P-MAC\"}', 'running')")
            app.set_worker(c, "mac", "render", "idle", host="mac")
            self.assertEqual(app.release_from_mac(c), [])                  # Mac on and here: its video
            c.execute("UPDATE workers SET heartbeat_at='epoch' WHERE host='mac'")
            self.assertEqual(app.release_from_mac(c), [])                  # still running there: wait for the reaper
            c.execute("UPDATE jobs SET status='queued'")
            self.assertEqual(app.release_from_mac(c), ["P-MAC"])
        self.assertEqual(self.one("SELECT status || ' ' || visuals FROM productions WHERE id='P-MAC'"), "assets stock")
        self.assertEqual(self.one("SELECT status FROM jobs WHERE kind='render'"), "failed")

    def test_a_conversation_waits_for_the_mac_and_never_becomes_stock(self):
        import production
        start = next(sql for kind, sql in app.STAGES if kind == "start_production")
        with self.db() as c:
            c.execute("UPDATE settings SET value = value || '{\"max_in_flight_per_channel\": 1}' WHERE key='content'")
            c.execute("UPDATE channels SET status='active' WHERE id='CH06'")
            c.execute("INSERT INTO topics (channel_id, title, normalized, status, score, qa) VALUES ('CH06', 'next', 'next', 'candidate', 99, '{\"passed\": true}')")
            queued = lambda: {"channel_id": "CH06"} in [r[0] for r in c.execute(start).fetchall()]
            self.assertTrue(queued())
            tid = c.execute("INSERT INTO topics (channel_id, title, normalized, status) VALUES ('CH06', 'talk', 'talk', 'used') RETURNING id").fetchone()[0]
            c.execute("INSERT INTO productions (id, channel_id, topic_id, format, template, storage_path, status, source) "
                      "VALUES ('P-TALK', 'CH06', %s, 'short-9x16', 'explainer', '/tmp/p-talk', 'rendering', 'auto')", (tid,))
            c.execute("INSERT INTO settings (key, value) VALUES ('mac_render', '{\"enabled\": false}') ON CONFLICT (key) DO UPDATE SET value=excluded.value")
            self.assertTrue(production.draws_with_blender(c, "P-TALK"))
            self.assertEqual(app.release_from_mac(c), [])
            self.assertFalse(queued())                                          # it holds its slot, so AI news does not pile up

    def test_only_a_persons_revision_waits_for_the_mac_and_it_holds_no_slot(self):
        start = next(sql for kind, sql in app.STAGES if kind == "start_production")
        with self.db() as c:
            c.execute("UPDATE settings SET value = value || '{\"max_in_flight_per_channel\": 1}' WHERE key='content'")
            c.execute("UPDATE channels SET status='active' WHERE id='CH02'")
            c.execute("INSERT INTO topics (channel_id, title, normalized, status, score, qa) VALUES ('CH02', 'next', 'next', 'candidate', 99, '{\"passed\": true}')")
            for pid, actor in (("P-BOT", "quality-bot"), ("P-OWNER", "owner")):
                tid = c.execute("INSERT INTO topics (channel_id, title, normalized, status) VALUES ('CH02', %s, %s, 'used') RETURNING id", (pid, pid)).fetchone()[0]
                c.execute("INSERT INTO productions (id, channel_id, topic_id, format, template, storage_path, status, source, visuals) "
                          "VALUES (%s, 'CH02', %s, 'short-9x16', 'explainer', %s, 'rendering', 'auto', 'blender')", (pid, tid, str(self.tmp / pid)))
                baseline = {stage: revise.input_hash(c, pid, stage) for stage in revise.INPUTS}
                c.execute("INSERT INTO events (actor, entity, entity_id, action, detail) VALUES (%s, 'production', %s, 'revision', %s)",
                          (actor, pid, json.dumps({"baseline": baseline, "forced": []})))
                c.execute("INSERT INTO feedback (production_id, channel_id, decision, reviewer) VALUES (%s, 'CH02', 'revise', %s)", (pid, actor))
            self.assertEqual(app.release_from_mac(c), ["P-BOT"])
        self.assertIsNone(revise.skip("assets", {"production_id": "P-BOT"}))   # inputs are unchanged, but it has no footage yet
        with self.db() as c:
            c.execute("UPDATE productions SET status='failed' WHERE id='P-BOT'")
            waiting = [p["channel_id"] for (p,) in c.execute(start).fetchall()]
            self.assertIn("CH02", waiting)                                      # P-OWNER still waits, without blocking the channel
            c.execute("UPDATE productions SET status='tts' WHERE id='P-OWNER'")
            self.assertNotIn("CH02", [p["channel_id"] for (p,) in c.execute(start).fetchall()])   # real work still counts

    def test_captions_too_fast_slow_the_voice_before_rendering(self):
        import numpy as np, soundfile, io
        import speech
        text = "Extraordinarily complicated manufacturing requirements notwithstanding everybody succeeded."
        wav = io.BytesIO(); soundfile.write(wav, np.zeros(24000 * 3, dtype="float32"), 24000, format="WAV")
        said = [mock.Mock(word=w, start=0.4 * i, end=0.4 * i + 0.35) for i, w in enumerate(text.split())]
        whisper = mock.Mock(WhisperModel=lambda *a, **k: mock.Mock(transcribe=lambda *a, **k: ([mock.Mock(words=said)], None)))
        with self.db() as c:
            tid = c.execute("INSERT INTO topics (channel_id, title, normalized) VALUES ('CH01', 'fast', 'fast') RETURNING id").fetchone()[0]
            c.execute("INSERT INTO productions (id, channel_id, topic_id, format, template, storage_path, status, source, voice_speed) "
                      "VALUES ('P-FAST', 'CH01', %s, 'short-9x16', 'explainer', %s, 'subtitles', 'auto', 1.0)", (tid, str(self.tmp / "P-FAST")))
            production.save_artifact(c, "P-FAST", "script", "script-v{v}.txt", text)
            production.save_artifact(c, "P-FAST", "narration", "n-v{v}.wav", wav.getvalue(), {"duration_s": 3, "voice": {"speed": 1.0}})
        with mock.patch.dict(sys.modules, {"faster_whisper": whisper}):
            out = speech.subtitles({"production_id": "P-FAST"})
            self.assertEqual(self.one("SELECT status FROM productions WHERE id='P-FAST'"), "tts")
            self.assertEqual(float(self.one("SELECT voice_speed FROM productions WHERE id='P-FAST'")), out["slower_voice"])
            self.assertLess(out["slower_voice"], 1.0)
            self.assertEqual(self.one("SELECT count(*) FROM artifacts WHERE production_id='P-FAST' AND kind='srt'"), 0)
            with self.db() as c:   # already at the slowest voice: stop here, a render would only be rejected
                production.save_artifact(c, "P-FAST", "narration", "n-v{v}.wav", wav.getvalue(), {"duration_s": 3, "voice": {"speed": speech.MIN_SPEED}})
            with self.assertRaisesRegex(RuntimeError, "too fast to read"):
                speech.subtitles({"production_id": "P-FAST"})
            with self.db() as c:   # a person's own script keeps the voice they chose
                c.execute("UPDATE productions SET source='script' WHERE id='P-FAST'")
            self.assertFalse(speech.subtitles({"production_id": "P-FAST"})["reading_speed_ok"])
        self.assertEqual(self.one("SELECT status FROM productions WHERE id='P-FAST'"), "assets")

    def test_a_revised_script_video_goes_back_to_blender(self):
        script = ("Most shops answer too slowly. " + "We reply to every customer message within five minutes, and sales follow. " * 10).encode()
        niche = self.call(curated.create_niche, "Shop Talk", "", "flat-2d", "en", "owner")["id"]
        pid = self.call(curated.assign, self.upload("redo.txt", script), niche, "owner")["production_id"]
        with self.db() as c:  # drawn with stock footage the first time, then reviewed
            c.execute("UPDATE productions SET status='awaiting_review', visuals='stock', style='blender-3d' WHERE id=%s", (pid,))
        app.review(pid, app.ReviewIn(decision="revise", notes="again", reviewer="owner"))
        self.assertEqual(self.one("SELECT status || ' ' || visuals FROM productions WHERE id=%s", pid), "storyboard blender")
        with self.db() as c:  # no Mac in sight, or its switch off: the revision waits for it
            c.execute("UPDATE productions SET status='rendering' WHERE id=%s", (pid,))
            self.assertEqual(app.release_from_mac(c), [])
            c.execute("INSERT INTO settings (key, value) VALUES ('mac_render', '{\"enabled\": false}') ON CONFLICT (key) DO UPDATE SET value=EXCLUDED.value")
            self.assertEqual(app.release_from_mac(c), [])
        self.assertEqual(self.one("SELECT visuals FROM productions WHERE id=%s", pid), "blender")

    def test_curated_flow(self):
        # a new niche with a dry-run account; seeded channels keep their settings
        self.assertEqual(self.one("SELECT string_agg(slug, ',' ORDER BY id) FROM niches"),
                         "applied-ai-tech,business-finance,science-engineering,history-documentary,agy-ai-mind")
        niche = self.call(curated.create_niche, "Shop Talk", "", "flat-2d", "en", "owner")
        cid = niche["id"]
        self.assertEqual(niche, {"id": "CH07", "slug": "shop-talk"})
        with self.db() as c:
            mine = app.acc.add(c, cid, "dryrun", "test")
            c.execute("UPDATE platform_accounts SET enabled=true WHERE id=%s OR channel_id='CH01'", (mine,))
        app.feed_once()
        self.assertEqual(self.one("SELECT count(*) FROM jobs WHERE payload->>'channel_id'=%s", cid), 0)  # no auto production

        # every account can be removed; one with published history is hidden and disconnected, not deleted
        with self.db() as c:
            old = app.acc.add(c, cid, "dryrun", "old")
            tid = c.execute("INSERT INTO topics (channel_id, title, normalized) VALUES (%s, 'gone', 'gone') RETURNING id", (cid,)).fetchone()[0]
            c.execute("INSERT INTO productions (id, topic_id, channel_id, format, template, storage_path, status) VALUES ('P-REMOVE', %s, %s, 'short-9x16', 't', '/tmp', 'scheduled')", (tid, cid))
            c.execute("INSERT INTO approvals (production_id, reviewer, decision, render_sha256, metadata_sha256) "
                      "VALUES ('P-REMOVE', 'owner', 'approve', 'a', 'b')")
            c.execute("INSERT INTO publications (production_id, platform_account_id, approval_id, status, scheduled_for) "
                      "SELECT 'P-REMOVE', %s, max(id), 'scheduled', now() + interval '1 day' FROM approvals", (old,))
            app.acc.remove(c, old)
            self.assertNotIn(old, [a["id"] for a in app.acc.overview(c)["accounts"]])
            self.assertEqual(c.execute("SELECT status FROM publications WHERE platform_account_id=%s", (old,)).fetchone()[0], "removed")
            self.assertEqual(c.execute("SELECT status FROM productions WHERE id='P-REMOVE'").fetchone()[0], "approved")
            with self.assertRaises(LookupError):
                app.acc.update(c, old, enabled=True)
            c.execute("DELETE FROM publications WHERE production_id='P-REMOVE'")
            c.execute("DELETE FROM approvals WHERE production_id='P-REMOVE'")
            c.execute("DELETE FROM productions WHERE id='P-REMOVE'")
            c.execute("DELETE FROM topics WHERE id=%s", (tid,))

        # 1 + 4: upload with a dropped connection, assign, run to review
        data = self.video()
        uid = self.upload("talk.mp4", data, drop_after=1) if len(data) > 1 << 20 else self.upload("talk.mp4", data)
        self.assertEqual(self.one("SELECT status FROM uploads WHERE id=%s", uid), "inbox")
        self.assertEqual((self.tmp / "nas/inbox" / uid / "talk.mp4").read_bytes(), data)

        # 2: a second copy, by the dashboard or by hand, is refused
        with self.assertRaisesRegex(curated.Refused, "already uploaded"):
            self.upload("again.mp4", data)
        (self.tmp / "nas/inbox/by-hand.mp4").write_bytes(data)
        self.assertEqual(self.call(curated.scan), [])                      # waits until the size is stable
        self.assertEqual([s for _, s in self.call(curated.scan)], ["duplicate"])
        self.assertEqual(self.call(curated.scan), [])
        self.assertEqual(self.one("SELECT count(*) FROM uploads WHERE status='inbox'"), 1)

        app.feed_once()
        self.assertEqual(self.one("SELECT count(*) FROM productions"), 0)    # unassigned never enters the pipeline
        pid = self.call(curated.assign, uid, cid, "owner")["production_id"]
        self.assertTrue((self.tmp / "nas/shop-talk" / uid / "talk.mp4").is_file())
        self.drain()
        self.assertEqual(self.one("SELECT status FROM productions WHERE id=%s", pid), "storyboard")
        self.assertEqual(self.one("SELECT string_agg(kind, ',') FROM jobs WHERE status='queued' AND kind LIKE '%%storyboard'"), "curated_storyboard")
        worker, api = self.mac()
        self.storyboard(worker, api)
        self.drain(skip="render")
        # switched off in the dashboard: the Mac gets nothing and the server would take the render
        self.assertFalse(app.set_mac_render(app.MacRender(enabled=False, actor="owner"))["enabled"])
        self.assertIsNone(worker.step(api))
        job = app.claim_local("server-render-0", "render")
        self.assertEqual(job["kind"], "render")
        with self.db() as c:
            c.execute("UPDATE jobs SET status='queued', attempts=0, worker=NULL WHERE id=%s", (job["id"],))
        state = app.set_mac_render(app.MacRender(enabled=True, actor="owner"))
        self.assertEqual((state["enabled"], state["online"]), (True, False))  # listed again at its next poll
        self.assertIsNone(app.claim_local("server-render-0", "render"))  # back on: the server leaves it to the Mac
        self.assertTrue(worker.step(api))                              # the Mac renders it
        self.drain(skip="render")
        errors = self.one("SELECT string_agg(error, '; ') FROM jobs WHERE status='dead'")
        self.assertEqual(self.one("SELECT status FROM productions WHERE id=%s", pid), "awaiting_review", errors)

        detail = app.production_detail(pid)
        self.assertEqual((detail["source"], detail["metadata"]["generated"]), ("video", True))
        m = detail["qa"]["checks"]["measurements"]
        self.assertEqual((m["width"], m["height"], m["has_audio"]), (1920, 1080, True))  # a video upload is long-form
        self.assertNotIn("Today we sold. Today", detail["script"])
        if keep := os.environ.get("E2E_KEEP"):
            shutil.copy(next((self.tmp / "work/projects").glob(f"*/*/{pid}/renders/*.mp4")), Path(keep) / "curated.mp4")

        # 7: the bot is never queued or called
        with self.db() as c:
            c.execute("UPDATE productions SET updated_at=now() - interval '1 hour' WHERE id=%s", (pid,))
        self.drain()
        self.assertEqual(self.one("SELECT count(*) FROM jobs WHERE kind='bot_review'"), 0)

        # the timeline editor: a person's edit is checked like Claude's, re-rendered by the server, and the old version stays
        ed = self.call(stages.editor_state, pid)
        self.assertTrue(ed["editable"])
        reply = {**ed["reply"], "caption_style": "plain"}
        with self.assertRaises(ValueError):  # a range outside the transcript is refused and changes nothing
            self.call(stages.edit_storyboard, pid, {**reply, "keep": [{"first": 0, "last": 9999}]}, "owner")
        self.assertEqual(self.one("SELECT status FROM productions WHERE id=%s", pid), "awaiting_review")
        app.set_mac_render(app.MacRender(enabled=False, actor="owner"))
        self.call(stages.edit_storyboard, pid, reply, "owner", {"0": "Todays"})
        self.drain()
        self.assertEqual(self.call(stages.editor_state, pid)["words"][0][1], "Todays")
        self.assertEqual(self.one("SELECT status FROM productions WHERE id=%s", pid), "awaiting_review",
                         self.one("SELECT string_agg(error, '; ') FROM jobs WHERE status='dead'"))
        self.assertEqual(self.one("SELECT count(*) FROM artifacts WHERE production_id=%s AND kind='storyboard'", pid), 2)
        self.assertEqual(self.one("SELECT count(*) FROM events WHERE action='curated_timeline_edit'"), 1)

        # thumbnail picker: a frame inside the video becomes a new version bound to the render; one past the end is refused
        n = self.one("SELECT count(*) FROM artifacts WHERE production_id=%s AND kind='thumbnail'", pid)
        app.pick_thumbnail(pid, app.ThumbIn(at_s=1.0, actor="owner"))
        self.assertEqual(self.one("SELECT count(*) FROM artifacts WHERE production_id=%s AND kind='thumbnail'", pid), n + 1)
        with self.assertRaises(app.HTTPException):
            app.pick_thumbnail(pid, app.ThumbIn(at_s=3000, actor="owner"))

        # thumbnail candidates and a custom picture: bad files are refused, a PNG becomes the newest thumbnail version
        frames = app.thumbnail_frames(pid, 4)["frames"]
        self.assertEqual(len(frames), 4)
        self.assertTrue(frames[0]["data"].startswith("data:image/jpeg;base64,"))
        png = bytes.fromhex("89504e470d0a1a0a") + b"\0" * 20
        for bad in (b"GIF89a....", png + b"\0" * (2 * 1024 * 1024)):
            with self.assertRaises(ValueError):
                self.call(render.save_custom_thumbnail, pid, bad)
        v = self.call(render.save_custom_thumbnail, pid, png)
        self.assertEqual(self.one("SELECT max(version) FROM artifacts WHERE production_id=%s AND kind='thumbnail'", pid), v)
        self.assertTrue(self.one("SELECT meta->>'custom' FROM artifacts WHERE production_id=%s AND kind='thumbnail' AND version=%s", pid, v))

        # pre-flight: the next channel slot, and what is wrong with a time that is already past
        plan = app.preflight(pid, datetime(2020, 1, 1, tzinfo=timezone.utc))
        self.assertTrue(plan["next_slot"])
        self.assertTrue(plan["problems"])
        self.assertEqual(app.preflight(pid, None)["problems"], [])

        # caption rules are stored per niche, shown on the niches list, and bad ones are refused
        self.call(lambda c: curated.update_niche(c, cid, "owner", caption_rules={"keywords": 3, "hashtags": False, "samples": ["Forty units in a day"]}))
        self.assertEqual(next(n for n in self.call(curated.niches)["niches"] if n["id"] == cid)["caption_rules"]["keywords"], 3)
        with self.assertRaises(curated.Refused):
            self.call(lambda c: curated.update_niche(c, cid, "owner", caption_rules={"keywords": 99}))

        # edit the title, approve, publish to this niche's account only (dry run)
        self.call(stages.edit_metadata, pid, "Forty units in a day", "How we did it.", "owner")
        app.review(pid, app.ReviewIn(decision="approve", notes="good", reviewer="owner"))
        self.drain()
        self.assertEqual(self.one("SELECT string_agg(DISTINCT pa.channel_id, ',') FROM publications pu "
                                  "JOIN platform_accounts pa ON pa.id=pu.platform_account_id"), cid)
        for action in ("upload_registered", "upload_assigned", "transcribe", "curated_approve"):
            self.assertTrue(self.one("SELECT detail->>'sha256' FROM events WHERE action=%s LIMIT 1", action), action)

        # a curated review neither counts for the automatic pipeline's stall alarm nor retunes the channel's script QA
        with mock.patch.dict(os.environ, {"WORK_DIR": str(self.tmp)}), mock.patch.object(ops, "_probe", return_value=True), self.db() as c:
            self.assertIsNone(ops.checks(c, c.execute("SELECT value FROM settings WHERE key='ops'").fetchone()[0])["pipeline_stall"])
            app.reset_stalled(c)
            self.assertIsNone(analytics.calibrate_from_audience(c, cid))

        # 3: a script skips the LLM script step and is labelled human-supplied
        script = ("Most shops answer too slowly. " + "We reply to every customer message within five minutes, and sales follow. " * 10).encode()
        sid = self.upload("tip.txt", script)
        spid = self.call(curated.assign, sid, cid, "owner")["production_id"]
        with mock.patch.object(app, "ENABLED", {"script", "storyboard"}):
            app.feed_once()
        self.assertEqual(self.one("SELECT count(*) FROM jobs WHERE kind='script'"), 0)
        self.assertEqual(self.one("SELECT count(*) FROM jobs WHERE kind='storyboard' AND payload->>'production_id'=%s", spid), 1)
        self.assertTrue(app.production_detail(spid)["script_meta"]["human_supplied"])
        bad = self.upload("short.txt", b"Too short.")
        with self.assertRaisesRegex(curated.Refused, "script checks failed: length"):
            self.call(curated.assign, bad, cid, "owner")

        # pausing stops new productions
        self.call(curated.update_niche, cid, "owner", None, None, None, None, "paused")
        with self.assertRaisesRegex(curated.Refused, "paused"):
            self.call(curated.assign, bad, cid, "owner")

        # with the Mac switched off the server does everything itself, including taking back a job the Mac was running
        self.call(curated.update_niche, cid, "owner", None, None, None, None, "active")
        mid = self.upload("solo.mp4", self.video(20))
        solo = self.call(curated.assign, mid, cid, "owner")["production_id"]
        self.drain(skip="curated_storyboard")
        held = app.claim("mac", "curated_storyboard", "mac")
        self.assertEqual(held["payload"]["production_id"], solo)
        self.assertEqual(app.set_mac_render(app.MacRender(enabled=False, actor="owner")), {"enabled": False, "online": False, "busy": False})
        self.assertEqual(self.one("SELECT status FROM jobs WHERE id=%s", held["id"]), "queued")
        self.assertIsNone(worker.step(api))
        # kept, so the office keeps its room, but shown as switched off
        self.assertEqual({w["state"] for w in app.workers()["workers"] if w["host"] == "mac"}, {"off"})
        with self.assertRaises(urllib.error.HTTPError) as refused:
            api.json("POST", f"/remote/jobs/{held['id']}/heartbeat", {"worker": "mac"})
        self.assertEqual(refused.exception.code, 409)
        self.drain(runner=app.claim_local)                              # the server's runners only
        self.assertEqual(self.one("SELECT status FROM productions WHERE id=%s", solo), "awaiting_review",
                         self.one("SELECT string_agg(error, '; ') FROM jobs WHERE production_id=%s OR payload->>'production_id'=%s", solo, solo))
        self.assertTrue(any("simple server rules" in w for w in app.production_detail(solo)["qa"]["checks"]["warnings"]))

        # 5: a corrupt file dead-letters with an alert, and is not reworked
        cid = self.upload("broken.mp4", b"not a video at all" * 100)
        cpid = self.call(curated.assign, cid, "CH01", "owner")["production_id"]
        self.drain()
        self.assertIn("broken.mp4: corrupt", self.one("SELECT error FROM jobs WHERE status='dead' AND payload->>'production_id'=%s", cpid))
        self.assertTrue(any("broken.mp4" in a for a in self.alerts))
        with self.db() as c:
            c.execute("UPDATE jobs SET finished_at=now() - interval '1 hour' WHERE status='dead'")
            self.assertEqual(app.heal(c), [])


if __name__ == "__main__":
    unittest.main()


class LongForm(unittest.TestCase):
    def test_frame_and_caption_layout_follow_the_format(self):
        import curated_stages, render
        cfg = {"width": 1080, "height": 1920, "subtitle_margin_v": 420, "fps": 30}
        self.assertIs(render.frame(cfg, "short-9x16"), cfg)
        wide = render.frame(cfg, render.LONG)
        self.assertEqual((wide["width"], wide["height"]), (1920, 1080))
        inputs = {"render": wide, "palette": {"accent": "#38BDF8"}, "brand": None, "fonts": {"display": "Anton"}, "words": [{"w": "Hello.", "s": 0.0, "e": 0.5}],
                  "board": {"caption_style": "karaoke", "emphasis": [], "callouts": [], "duration_s": 5.0, "hook": {"text": "Hello.", "start": 0.0}}}
        ass = curated_stages.captions(inputs)
        self.assertIn("PlayResX: 1920", ass)
        self.assertIn(",60,60,60,1", ass)   # the headline sits near the top of a 1080 px tall frame

    def test_upright_upload_gets_bars_not_a_crop(self):
        import json, subprocess, tempfile
        from pathlib import Path
        import sandbox
        with tempfile.TemporaryDirectory() as d:
            folder = Path(d)
            subprocess.run(["ffmpeg", "-loglevel", "error", "-f", "lavfi", "-i", "color=c=white:s=360x640:d=1", "-f", "lavfi", "-i", "sine=d=1",
                            "-shortest", "-pix_fmt", "yuv420p", "-f", "mov", str(folder / "input")], check=True)
            sandbox.ingest(folder, 60, landscape=True)
            probe = json.loads(subprocess.run(["ffprobe", "-v", "error", "-show_streams", "-of", "json", str(folder / "clean.mp4")], capture_output=True, text=True).stdout)
            self.assertEqual((probe["streams"][0]["width"], probe["streams"][0]["height"]), (1920, 1080))
            corner = subprocess.run(["ffmpeg", "-loglevel", "error", "-i", str(folder / "clean.mp4"), "-vf", "crop=4:4:0:540,format=gray", "-frames:v", "1", "-f", "rawvideo", "-"], capture_output=True).stdout
            self.assertLess(max(corner), 40)


class SoundEffects(unittest.TestCase):
    @unittest.skipUnless(shutil.which("ffmpeg"), "needs ffmpeg")
    def test_effects_are_in_the_render_and_can_be_switched_off(self):
        import curated_stages
        def loudness(path, start, length):
            err = subprocess.run(["ffmpeg", "-nostats", "-ss", str(start), "-t", str(length), "-i", str(path), "-af", "astats=metadata=0", "-f", "null", "-"],
                                 capture_output=True, text=True).stderr
            return float(next(l for l in err.splitlines() if "RMS level dB" in l and "Overall" not in l).split()[-1]) if "RMS level dB" in err else -120.0
        with tempfile.TemporaryDirectory() as d:
            work = Path(d)
            subprocess.run(["ffmpeg", "-loglevel", "error", "-f", "lavfi", "-i", "testsrc=s=320x180:r=30:d=6", "-f", "lavfi", "-i", "anullsrc=r=48000:cl=mono",
                            "-t", "6", "-shortest", "-pix_fmt", "yuv420p", str(work / "source.mp4")], check=True)   # a silent speaker: any sound is an effect
            said = words("We sold 40 units to Acme today. It was great.")
            board = {"segments": [[0.0, 6.0]], "duration_s": 6.0, "caption_style": "plain", "emphasis": [], "callouts": [],
                     "hook": {"text": "We sold.", "start": 0.5}}
            inputs = {"style_id": "flat-2d", "render": {"width": 320, "height": 180, "fps": 30, "subtitle_margin_v": 20}, "palette": {"accent": "#38BDF8"},
                      "brand": None, "fonts": {"display": "Anton"}, "words": said, "broll": [], "board": board}
            enc = ["-c:v", "libx264", "-preset", "ultrafast"]
            with_fx = curated_stages.compose(work, inputs, {"source": work / "source.mp4"}, enc)
            self.assertGreater(loudness(with_fx, 0.5, 0.3), -60)          # the hit at the headline
            (work / "final.mp4").rename(work / "fx.mp4")
            off = curated_stages.compose(work, {**inputs, "render": {**inputs["render"], "sfx": False}}, {"source": work / "source.mp4"}, enc)
            self.assertLess(loudness(off, 0.5, 0.3), -60)                 # switched off: silence


class ManyCuts(unittest.TestCase):
    @unittest.skipUnless(shutil.which("ffmpeg"), "needs ffmpeg")
    def test_many_cuts_stay_in_sync(self):
        import curated_stages
        with tempfile.TemporaryDirectory() as d:
            work = Path(d)
            subprocess.run(["ffmpeg", "-loglevel", "error", "-f", "lavfi", "-i", "testsrc=s=320x180:r=30:d=20", "-f", "lavfi", "-i", "sine=d=20",
                            "-shortest", "-pix_fmt", "yuv420p", str(work / "source.mp4")], check=True)
            segments = [[round(i * 0.45, 3), round(i * 0.45 + 0.37, 3)] for i in range(40)]  # 0.37 s is not a whole number of frames
            total = round(sum(e - s for s, e in segments), 3)
            inputs = {"render": {"width": 320, "height": 180, "fps": 30, "subtitle_margin_v": 20}, "palette": {"accent": "#38BDF8"}, "brand": None,
                      "fonts": {"display": "Anton"}, "words": [{"w": "Hi.", "s": 0.0, "e": 0.5}], "broll": [],
                      "board": {"segments": segments, "duration_s": total, "caption_style": "plain", "emphasis": [], "callouts": [], "hook": {"text": "Hi.", "start": 0.0}}}
            out = curated_stages.compose(work, inputs, {"source": work / "source.mp4"}, ["-c:v", "libx264", "-preset", "ultrafast"])
            probe = json.loads(subprocess.run(["ffprobe", "-v", "error", "-show_streams", "-of", "json", str(out)], capture_output=True, text=True).stdout)
            for stream in probe["streams"]:
                self.assertAlmostEqual(float(stream["duration"]), total, delta=0.1, msg=stream["codec_type"])
