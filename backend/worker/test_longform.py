"""Phase 12: episodes, Shorts cut from them, thumbnail tests. The last class runs the whole chain against a real database."""
import json, os, random, shutil, subprocess, tempfile, unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

os.environ.setdefault("DATABASE_URL", "postgresql://localhost/fphouse")
os.environ.setdefault("WORKER_TOKEN", "test-token")

import numpy as np
import soundfile as sf

import test_curated as base
import app, handlers, learning, llm, production, publishing
import analytics, animate, clips, longform, motion_plan, packaging, render

FACTS = [f"The harbour of Alexandria held {100 + i} ships in the winter storage halls near the old lighthouse." for i in range(30)]
SHEET = {"topic": "Alexandria harbour", "article": "Alexandria", "facts": FACTS, "source_url": "https://en.wikipedia.org/wiki/Alexandria",
         "numbers": sorted({str(100 + i) for i in range(30)})}
CFG = {"banned_phrases": ["in this video"], "long": {"min_words": 300, "max_words": 1400, "target_words": 480}}


def board(sizes, chapters=None):
    """sizes: words per scene; chapters: chapter of each scene."""
    scenes = [{"scene": i, "narration": " ".join(["Word"] * (n - 1) + ["end."]), "highlight_words": [], **({"chapter": chapters[i - 1]} if chapters else {})} for i, n in enumerate(sizes, 1)]
    out = {"scenes": scenes}
    if chapters:
        out["chapters"] = [{"title": f"Part {n}", "question": f"Why part {n}?", "model": "A gate."} for n in range(max(chapters) + 1)]
    words, t = [], 0.07
    for sc in scenes:
        for w in sc["narration"].split():
            words.append({"w": w, "s": round(t, 3), "e": round(t + 0.31, 3)})
            t += 0.373
    return out, words, round(t, 3)


class Outline(unittest.TestCase):
    good = {"cold_open": "Why did the ships vanish? " + "The harbour kept every ship it could hold through the long winter storms. " * 3,
            "takeaway": "A harbour is a promise that the sea will wait for you outside. " * 4,
            "chapters": [{"title": f"Gate {i}", "question": "Who paid?", "model": "A gate slows a crowd.", "facts": [1, 2, 3]} for i in range(3)]}

    def test_accepts_a_sound_outline_and_names_every_fault(self):
        self.assertEqual(len(longform.check_outline(self.good, SHEET, CFG, 10)["chapters"]), 3)
        bad = {**self.good, "takeaway": "It cost 999 coins.", "chapters": [{**self.good["chapters"][0], "question": "Who paid", "facts": [900]}]}
        with self.assertRaises(ValueError) as e:
            longform.check_outline(bad, SHEET, CFG, 10)
        for part in ("999", "3 to 5 chapters", "takeaway", "question mark", "at least 3 fact numbers"):
            self.assertIn(part, str(e.exception))


class Chapters(unittest.TestCase):
    def test_spans_timestamps_and_titles(self):
        b, words, audio = board([40, 40, 40, 40, 40], [0, 1, 1, 2, 3])
        times = render.scene_times(b["scenes"], words, audio)
        spans = render.chapter_spans(b, times)
        self.assertEqual([s[0] for s in spans], ["Part 0", "Part 1", "Part 2", "Part 3"])
        self.assertTrue(longform.timestamps(spans).startswith("0:00 Part 0\n0:14 Part 1\n"))
        self.assertTrue(longform.timestamps([("Cold open", 1.8, 10.0), ("Gate 1", 10.0, 20.0)]).startswith("0:00 Cold open\n0:10 Gate 1"))
        shown = animate.cards(b, times)
        self.assertEqual(len(shown), 3)                       # the cold open shows its spoken hook instead
        plan = motion_plan.build_plan("flat-2d", b, words, audio)
        self.assertEqual((plan["width"], plan["height"], len(plan["text"])), (1920, 1080, 4))


class PickClips(unittest.TestCase):
    def scenes(self, n=24, per_chapter=6, seconds=10):
        return [{"narration": f"Why did ship {100 + i} sink? The crew of Alexandria left.", "chapter": i // per_chapter, "start": i * seconds, "end": (i + 1) * seconds, "energy": 0.1} for i in range(n)]

    def test_whole_scenes_one_chapter_no_overlap(self):
        sc = self.scenes()
        got = clips.pick_clips(sc, 240, 3)
        self.assertEqual(len(got), 3)
        self.assertEqual(len({sc[a]["chapter"] for a, _ in got}), 3)
        for a, b in got:
            self.assertEqual(sc[a]["chapter"], sc[b]["chapter"])
            self.assertTrue(clips.MIN_S <= sc[b]["end"] - sc[a]["start"] <= clips.MAX_S)
        more = clips.pick_clips(sc, 240, 3, taken=got)
        self.assertFalse(any(a <= y and x <= b for a, b in more for x, y in got))

    def test_never_opens_mid_thought_and_follows_retention(self):
        sc = self.scenes()
        for s in sc:
            s["narration"] = "But this came later. " + s["narration"]
        self.assertEqual(clips.pick_clips(sc, 240, 3), [])
        curve = [[x / 100, 1.5 if 0.5 <= x / 100 < 0.75 else 0.4] for x in range(100)]
        a, b = clips.pick_clips(self.scenes(), 240, 1, curve)[0]
        self.assertEqual(self.scenes()[a]["chapter"], 2)

    def test_hook_card_and_funnel(self):
        sc, ch = self.scenes(), [{"title": f"Gate {i}", "question": "Who opened the gate?"} for i in range(4)]
        self.assertEqual(clips.hook_card(sc, ch, 6), "Who opened the gate?")
        self.assertEqual(clips.hook_card(sc, ch, 7), "Why did ship 107 sink?")
        cfg = {"width": 1080, "height": 1920}
        self.assertEqual(render.funnel({}, {"accent": "#38BDF8"}, cfg, 40), "")
        out = render.funnel({"funnel": {"title": "How Alexandria \u2014 the {great} harbour \u2014 kept a thousand ships safe"}}, {"accent": "#38BDF8"}, cfg, 40)
        self.assertNotRegex(out, "[\u2014\u2013]|\\{great\\}")
        self.assertIn("\\t(0,40000,\\fscx100)", out)


class Packages(unittest.TestCase):
    def test_every_thumbnail_text_stays_in_the_safe_zone(self):
        for text in ("WHO PAID?", "107 SHIPS", "THE LOST WINTER FLEET", "WHY?", "NOBODY WAS LOOKING"):
            x0, y0, x1, y1 = packaging.thumb_layout(text)["box"]
            self.assertTrue(x0 >= 64 and y0 >= 48 and x1 <= 1280 - 64 and y1 <= 720 - 48, text)
            self.assertFalse(x1 > packaging.STAMP[0] and y1 > packaging.STAMP[1], text)
        self.assertIsNone(packaging.thumb_layout("ELECTROENCEPHALOGRAPHERS"))

    def test_packages_are_checked(self):
        wanted = ["question", "number", "contrast"]
        good = [{"archetype": a, "title": f"The harbour story {a}", "thumb_text": "Who paid?"} for a in wanted]
        self.assertEqual([p["archetype"] for p in packaging.check_packages({"packages": good[::-1]}, wanted, "")], wanted)
        for broken in ({"thumb_text": "far too many words here"}, {"title": "Short"}, {"thumb_text": "999 ships"}):
            with self.assertRaises(ValueError):
                packaging.check_packages({"packages": [{**good[0], **broken}, *good[1:]]}, wanted, "107 ships")

    def test_verdict_needs_numbers_and_a_real_lead(self):
        self.assertEqual(packaging.verdict([(0, 5000, .04), (1, 5000, .07), (2, 5000, .05)], 200), {0: "lost", 1: "won", 2: "lost"})
        self.assertEqual(set(packaging.verdict([(0, 5000, .050), (1, 5000, .051)], 200).values()), {"inconclusive"})
        self.assertEqual(set(packaging.verdict([(0, 50, .01), (1, 5000, .09)], 200).values()), {"inconclusive"})

    def test_archetypes_and_days(self):
        self.assertEqual(len(set(packaging.pick_three({}, random.Random(1)))), 3)
        start = datetime(2026, 12, 1, 20, tzinfo=timezone.utc)
        self.assertEqual(packaging.days_live(start, start + timedelta(days=4)), {"20261202", "20261203", "20261204"})

    def test_shorts_traffic(self):
        self.assertEqual(analytics.from_shorts([["YT_SEARCH", 5, 9], ["SHORTS_CONTENT_LINKS", 7, 21]]), {"views": 7, "minutes": 21})

    def test_reach_aggregates_partitioned_rows_per_day(self):
        csv_body = (
            "date,video_id,country_code,video_thumbnail_impressions,video_thumbnail_impressions_ctr\n"
            "20261202,vid1,US,1000,0.08\n"
            "20261202,vid1,GB,500,0.02\n"
            "20261202,other,US,999,0.50\n"
        ).encode()
        responses = [
            json.dumps({"jobs": [{"id": "j1", "reportTypeId": "channel_reach_basic_a1"}]}).encode(),
            json.dumps({"reports": [{"startTime": "2026-12-02T00:00:00Z", "createTime": "2026-12-04T00:00:00Z", "downloadUrl": "https://r/1"}]}).encode(),
            csv_body,
        ]
        class _Resp:
            def __init__(self, data): self._d = data
            def read(self): return self._d
            def __enter__(self): return self
            def __exit__(self, *a): return False
        with mock.patch("urllib.request.urlopen", side_effect=[_Resp(r) for r in responses]):
            got = packaging.reach("tok", {"20261202"}, "vid1")
        self.assertEqual(got["20261202"][0], 1500)
        self.assertAlmostEqual(got["20261202"][1], 90.0 / 1500, places=6)


class FakeWriter:
    """Answers each writing task with text that obeys (or, once per part, breaks) its rules."""

    def __init__(self):
        self.calls = []

    def __call__(self, c, role, messages, max_tokens=0, production_id=None, task=None, **k):
        ask = messages[-1]["content"]
        self.calls.append(task)
        if task == "quality_review":
            return json.dumps({"decision": "approve", "confidence": 0.9, "reasons": ["great_hook"], "notes": "Clear and supported by the facts."}), {}
        if task == "packaging":
            wanted = [a for a in packaging.ARCHETYPES if f"- {a}:" in ask]
            return json.dumps({"packages": [{"archetype": a, "title": f"The harbour that kept its ships: {a[:8]}", "thumb_text": t} for a, t in zip(wanted, ("Who paid?", "The lost fleet", "Nobody looked"))]}), {}
        if task == "titles":
            return "Why the harbour gate stayed shut\nThe winter fleet of Alexandria\nOne gate, many ships", {}
        if "Plan a 5 to 10 minute episode" in ask:
            if self.calls.count("long_script") == 1:
                return "not json", {}
            return json.dumps({**Outline.good, "chapters": [{"title": f"Gate {i}", "question": f"Who opened gate {w}?", "model": "A gate slows a crowd.",
                                                             "facts": [i * 4 + 1, i * 4 + 2, i * 4 + 3]} for i, w in enumerate(("one", "two", "three"))]}), {}
        n = int(ask.split("narration: about ")[1].split()[0])
        numbers = [w for w in ask.split("FACTS:")[1].split("Episode about")[0].split() if w.isdigit()]
        text = f"Who opened the gate with {numbers[0]} ships waiting? "
        while len(text.split()) < n - 12:
            text += f"The harbour of Alexandria sheltered {numbers[len(text) % len(numbers)]} ships behind its long stone wall. "
        return json.dumps({"narration": text + "One gate was still open."}), {}


@unittest.skipUnless((base.PG_BIN / "initdb").is_file() and shutil.which("ffmpeg"), "needs postgresql@17 and ffmpeg")
class Chain(unittest.TestCase):
    """Proven Short -> episode -> published -> Shorts -> thumbnail test, with the real feeder, database and ffmpeg.
    Stand-ins: the language model, the voice and Whisper (a tone with even word times), the renderer and YouTube."""
    media, one, db_setup = base.EndToEnd.media, base.EndToEnd.one, base.EndToEnd.setUp

    def speak(self, payload):
        pid = payload["production_id"]
        with production.db() as c:
            words, t = [], 0.1
            for w in production.latest(c, pid, "script")[0].read_text().split():
                words.append({"w": w, "s": round(t, 3), "e": round(t + 0.3, 3)})
                t += 0.36
            wav = self.tmp / f"{pid}.wav"
            sf.write(wav, (0.2 * np.sin(np.arange(int(t * 24000)) / 18) * (1 + np.sin(np.arange(int(t * 24000)) / 4000)) / 2).astype("float32"), 24000)
            production.save_artifact(c, pid, "narration", "audio/narration-v{v}.wav", wav.read_bytes(), {"duration_s": round(t, 2)})
            production.save_artifact(c, pid, "words", "subtitles/words-v{v}.json", words)
            production.save_artifact(c, pid, "srt", "subtitles/captions-v{v}.srt", "1", {})
            production.set_status(c, pid, "assets", {})

    def draw(self, payload):
        """Stands in for the renderer service: a test picture of the right size and length under the real narration."""
        pid = payload["production_id"]
        with production.db() as c:
            words = json.loads(production.latest(c, pid, "words")[0].read_text())
            wav, meta = production.latest(c, pid, "narration")
            board = json.loads(production.latest(c, pid, "storyboard")[0].read_text())
            fmt = c.execute("SELECT format FROM productions WHERE id=%s", (pid,)).fetchone()[0]
            total = render.scene_times(board["scenes"], words, meta["duration_s"])[-1][1]
            size, out = "1920x1080" if fmt == "long-16x9" else "1080x1920", self.tmp / f"{pid}.mp4"
            render.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", f"testsrc2=s={size}:r=30", "-i", str(wav), "-af", render.narration_filter(wav, -14) + ",apad",
                        "-t", f"{total:.3f}", "-c:v", "libx264", "-preset", "ultrafast", "-crf", "40", "-pix_fmt", "yuv420p", "-c:a", "aac", str(out)])
            production.save_artifact(c, pid, "render", "renders/final-v{v}.mp4", out.read_bytes())
            production.set_status(c, pid, "video_qa", {})

    def drain(self):
        kinds = "start_production+script+storyboard+tts+assets+animate+render+video_qa+metadata+playback_check+clips+package_test+schedule"
        with mock.patch.object(app, "ENABLED", set(kinds.split("+"))):
            for _ in range(80):
                app.feed_once()
                job = app.claim("test", kinds)
                if not job:
                    return
                try:
                    out = handlers.REGISTRY[job["kind"]](job["payload"])
                except Exception as e:
                    self.fail(f"{job['kind']} {job['payload']}: {type(e).__name__}: {e}")
                app.finish(job, True, result=json.loads(json.dumps(out, default=str)), worker="test")

    def publish(self, pid, platform_account, video):
        """What schedule, publish and verify leave behind, without YouTube."""
        with self.db() as c:
            c.execute("INSERT INTO approvals (production_id, reviewer, decision, render_sha256, metadata_sha256) VALUES (%s,'owner','approve','a','b')", (pid,))
            pub = c.execute("INSERT INTO publications (production_id, platform_account_id, approval_id, status, scheduled_for, published_at, external_video_id, url, detail) "
                            "SELECT %s, %s, max(id), 'published', now(), now(), %s, %s, %s FROM approvals RETURNING id",
                            (pid, platform_account, video, f"https://youtube.com/watch?v={video}", json.dumps({"thumbnail": "set", "title": "The harbour"}))).fetchone()[0]
            c.execute("UPDATE productions SET status='published' WHERE id=%s", (pid,))
        return pub

    def test_whole_chain(self):
        self.db_setup()
        sheet = mock.Mock(return_value=SHEET)
        for p in (mock.patch.object(llm, "complete", FakeWriter()), mock.patch.object(production, "fact_sheet", sheet),
                  mock.patch.object(render, "notify_review"), mock.patch.object(clips, "WORK", self.tmp / "work"),
                  mock.patch.dict(handlers.REGISTRY, {"tts": self.speak, "render": self.draw})):
            p.start()
            self.addCleanup(p.stop)
        with self.db() as c:
            c.execute("UPDATE channels SET status=CASE WHEN id='CH03' THEN 'active' ELSE 'paused' END")
            c.execute("UPDATE settings SET value = jsonb_set(value, '{preset}', '\"ultrafast\"') WHERE key='render'")
            acc = app.acc.add(c, "CH03", "youtube", "main")
            tid = c.execute("INSERT INTO topics (channel_id, title, normalized, status, score) VALUES ('CH03','Alexandria harbour','alexandria harbour','used',90) RETURNING id").fetchone()[0]
            c.execute("INSERT INTO productions (id, channel_id, topic_id, format, template, storage_path, status) VALUES ('P-SHORT','CH03',%s,'short-9x16','explainer','/tmp/x','scheduled')", (tid,))
        short = self.publish("P-SHORT", acc, "short1")
        with self.db() as c:
            c.execute("INSERT INTO metrics_snapshots (publication_id, age_bucket, metrics, score) VALUES (%s,'7d','{\"views\": 900}',88)", (short,))

        self.drain()
        self.assertEqual(self.one("SELECT count(*) FROM productions"), 1)          # off until switched on
        with self.db() as c:
            c.execute("UPDATE settings SET value = jsonb_set(value, '{long}', (value->'long') || '{\"enabled\": true, \"min_words\": 300, \"target_words\": 480}') WHERE key='content'")
        # two channels with a proven topic: one episode at a time, also while its start is still queued
        with self.db() as c:
            c.execute("UPDATE channels SET status='active' WHERE id='CH04'")
            other = c.execute("INSERT INTO topics (channel_id, title, normalized, status, score) VALUES ('CH04','Rome','rome','used',90) RETURNING id").fetchone()[0]
            c.execute("INSERT INTO productions (id, channel_id, topic_id, format, template, storage_path, status) VALUES ('P-SHORT4','CH04',%s,'short-9x16','explainer','/tmp/y','scheduled')", (other,))
            acc4 = app.acc.add(c, "CH04", "youtube", "main")
        short4 = self.publish("P-SHORT4", acc4, "short4")
        with self.db() as c:
            c.execute("INSERT INTO metrics_snapshots (publication_id, age_bucket, metrics, score) VALUES (%s,'7d','{\"views\": 900}',88)", (short4,))
        longs = lambda: [p for k, p in app.feed_once() if p.get("format") == "long-16x9"]
        with mock.patch.object(app, "ENABLED", {"start_production"}):
            self.assertEqual([p["channel_id"] for p in longs()], ["CH03"])
            self.assertEqual(longs(), [])
        with self.db() as c:
            c.execute("UPDATE channels SET status='paused' WHERE id='CH04'")
        self.drain()
        ep = self.one("SELECT id FROM productions WHERE format='long-16x9'")
        self.assertEqual(self.one("SELECT status FROM productions WHERE id=%s", ep), "awaiting_review")
        self.assertEqual(self.one("SELECT timeout_s FROM jobs WHERE kind='script' AND payload->>'production_id'=%s", ep), 7200)
        checks = self.one("SELECT checks FROM qa_reports WHERE production_id=%s", ep)
        self.assertEqual((checks["measurements"]["width"], checks["measurements"]["height"], checks["checks"]["aspect_16_9"]), (1920, 1080, True))
        meta = app.production_detail(ep)["metadata"]
        self.assertRegex(meta["description"], r"Chapters\n0:00 Cold open\n0:\d\d Gate 0\n\d:\d\d Gate 1\n\d:\d\d Gate 2\n\d:\d\d The takeaway")
        self.assertEqual([t["text"] for t in app.production_detail(ep)["thumbnail_tests"]], [p["thumb_text"] for p in meta["packages"]])
        self.assertEqual((meta["format"], len(meta["packages"])), ("long-16x9", 3))
        self.assertNotIn("#shorts", meta["hashtags"])
        self.assertEqual(self.one("SELECT count(DISTINCT meta->>'archetype') FROM artifacts WHERE production_id=%s AND kind='thumbnail'", ep), 3)
        if keep := os.environ.get("E2E_KEEP"):
            for kind in ("render", "thumbnail"):
                for i, (path,) in enumerate(self.rows("SELECT path FROM artifacts WHERE production_id=%s AND kind=%s ORDER BY version", ep, kind)):
                    shutil.copy(path, Path(keep) / f"episode-{kind}{i}{Path(path).suffix}")

        # published: three Shorts from three chapters, once
        pub = self.publish(ep, acc, "long1")
        with mock.patch.object(publishing.YouTube, "token", return_value="t"), mock.patch.object(packaging, "reach", return_value={}):
            self.drain()
            self.drain()
        kids = self.rows("SELECT id, status, format, clip->>'first', storage_path FROM productions WHERE parent_id=%s ORDER BY id", ep)
        self.assertEqual([(k[1], k[2]) for k in kids], [("awaiting_review", "short-9x16")] * 3)
        self.assertEqual(len({k[4] for k in kids}), 3)
        d = app.production_detail(kids[0][0])
        self.assertIn(d["script"], app.production_detail(ep)["script"])
        self.assertIn("Full episode: https://youtube.com/watch?v=long1", d["metadata"]["description"])
        self.assertIn("watch?v=long1", d["metadata"]["pinned_comment"])
        self.assertEqual(d["qa"]["checks"]["measurements"]["height"], 1920)
        if keep:
            shutil.copy(self.one("SELECT path FROM artifacts WHERE production_id=%s AND kind='render'", kids[0][0]), Path(keep) / "clip.mp4")

        # new pictures keep the clip's words; only a new script may move it to another part
        with self.db() as c:
            c.execute("INSERT INTO feedback (production_id, channel_id, decision, reviewer) VALUES (%s,'CH03','revise','owner')", (kids[0][0],))
        with production.db() as c:
            clips.cut(c, kids[0][0])
        self.assertEqual(app.production_detail(kids[0][0])["script"], d["script"])

        # episodes and clips say nothing about templates, hook types or the script rules for Shorts
        with self.db() as c:
            c.execute("UPDATE productions SET status='awaiting_review' WHERE id=%s", (kids[1][0],))
            rules = c.execute("SELECT strategy->'qa' FROM channels WHERE id='CH03'").fetchone()[0]
        app.review(kids[1][0], app.ReviewIn(decision="revise", reasons=["too_long", "weak_hook"], notes="", reviewer="owner"))
        self.assertEqual(self.one("SELECT strategy->'qa' FROM channels WHERE id='CH03'"), rules)
        with self.db() as c:
            self.assertEqual(learning.arm_stats(c, "CH03", "hook_type"), {})
            c.execute("UPDATE productions SET status='awaiting_review' WHERE id=%s", (kids[1][0],))

        # the retention curve starts a second wave from other parts of the episode
        with self.db() as c:
            c.execute("INSERT INTO metrics_snapshots (publication_id, age_bucket, metrics) VALUES (%s,'7d',%s)",
                      (pub, json.dumps({"views": 400, "estimatedMinutesWatched": 900, "from_shorts": {"views": 30, "minutes": 60}, "retention": [[x / 100, 0.5] for x in range(100)]})))
        with mock.patch.object(app, "ENABLED", {"clips"}):
            self.assertEqual([k for k, _ in app.feed_once()], ["clips"])
            job = app.claim("test", "clips")
            handlers.REGISTRY["clips"](job["payload"])
            app.finish(job, True, result={}, worker="test")
            self.assertEqual(app.feed_once(), [])
        spans = self.rows("SELECT (clip->>'first')::int, (clip->>'last')::int FROM productions WHERE parent_id=%s ORDER BY 1", ep)
        self.assertGreaterEqual(len(spans), 3)
        self.assertTrue(all(a[1] < b[0] for a, b in zip(spans, spans[1:])), spans)

        # every new version shows a part nobody refused yet, until none is left
        seen = [tuple(r) for r in self.rows("SELECT (clip->>'first')::int, (clip->>'last')::int FROM productions WHERE parent_id=%s", ep)]
        for _ in range(20):
            with self.db() as c:
                c.execute("INSERT INTO feedback (production_id, channel_id, decision, reviewer) VALUES (%s,'CH03','revise','owner')", (kids[0][0],))
            try:
                with production.db() as c:
                    clips.cut(c, kids[0][0], may_move=True)
            except RuntimeError as e:
                self.assertIn("no other part", str(e))
                break
            seen.append(self.rows("SELECT (clip->>'first')::int, (clip->>'last')::int FROM productions WHERE id=%s", kids[0][0])[0])
        else:
            self.fail("clip revisions never run out")
        self.assertTrue(all(a[1] < b[0] for a, b in zip(sorted(seen), sorted(seen)[1:])), seen)

        # no report, no test: the failure shows instead of leaving a test nobody can read
        with mock.patch.object(publishing.YouTube, "token", return_value="t"), mock.patch.object(packaging, "reach", side_effect=OSError("403")):
            with self.db() as c:
                kept = c.execute("SELECT publication_id, variant, archetype, thumb_text, image, live_from FROM package_tests").fetchall()
                c.execute("DELETE FROM package_tests")
            with self.assertRaises(OSError):
                packaging.package_test({"publication_id": pub})
            self.assertEqual(self.one("SELECT count(*) FROM package_tests"), 0)
            with self.db() as c:
                for r in kept:
                    c.execute("INSERT INTO package_tests (publication_id, variant, archetype, thumb_text, image, live_from) VALUES (%s,%s,%s,%s,%s,%s)", r)

        # the thumbnail test: each one live in turn, the winner stays and its archetype gets the win
        shown = []
        with mock.patch.object(publishing.YouTube, "token", return_value="t"), mock.patch.object(publishing.YouTube, "set_thumbnail", lambda s, t, v, f: shown.append(Path(f).read_bytes()) or "set"):
            for _ in range(3):
                with self.db() as c:
                    c.execute("UPDATE package_tests SET live_from=live_from - interval '5 days', live_to=live_to - interval '5 days'")
                packaging.package_test({"publication_id": pub})
            with self.db() as c:
                c.execute("UPDATE package_tests SET live_from=live_from - interval '5 days', live_to=live_to - interval '5 days'")
            spans = {v: packaging.days_live(a, b) for v, a, b in self.rows("SELECT variant, live_from, live_to FROM package_tests")}
            with mock.patch.object(packaging, "reach", side_effect=OSError("403")):
                with self.assertRaises(OSError):
                    packaging.package_test({"publication_id": pub})
                with self.db() as c:   # ten days without numbers: back to the first choice
                    c.execute("UPDATE package_tests SET live_to=live_to - interval '10 days'")
                self.assertEqual(packaging.package_test({"publication_id": pub})["kept"], 0)
                self.assertEqual(shown.pop(), bytes(self.one("SELECT image FROM package_tests WHERE variant=0")))
                with self.db() as c:
                    c.execute("UPDATE package_tests SET outcome=NULL, live_to=live_to + interval '10 days'")
            seen = {day: (1000, 0.09 if v == 1 else 0.04) for v, days in spans.items() for day in days}
            with mock.patch.object(packaging, "reach", return_value=seen):
                self.assertEqual(packaging.package_test({"publication_id": pub})["kept"], 1)
        images = [bytes(r[0]) for r in self.rows("SELECT image FROM package_tests ORDER BY variant")]
        self.assertEqual(shown, [images[1], images[2], images[1]])
        won = self.one("SELECT archetype FROM package_tests WHERE outcome='won'")
        with self.db() as c:
            self.assertEqual(packaging.archetype_stats(c, "CH03")[won], (1, 0))
        row = app.portfolio_view()["episodes"][0]
        self.assertEqual((row["id"], row["shorts"] >= 3, row["from_shorts_views"], row["watch_lift_pct"], bool(row["thumbnail"])), (ep, True, 30, 7.1, True))
        with self.db() as c:   # the cap counts what llm.py records for a paid call
            capped = {"script_llm": "claude", "script_claude_daily_cap": 1}
            self.assertEqual(longform.script_revision.effective_role(c, capped), "claude")
            c.execute("INSERT INTO ai_usage (provider, model, task) VALUES ('anthropic','m','long_script')")
            self.assertEqual(longform.script_revision.effective_role(c, capped), "writer")
        with self.assertRaises(app.HTTPException):
            app.start_production_now(tid, "long-16x9")

    def rows(self, sql, *args):
        with self.db() as c:
            return c.execute(sql, args).fetchall()


if __name__ == "__main__":
    unittest.main()
