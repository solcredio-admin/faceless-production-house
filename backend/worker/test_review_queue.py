"""The review queue empties itself: unchanged repairs are rejected, a breaker reset sticks and releases what it held."""
import json, unittest
from unittest import mock

import test_curated as base
import app, multimodal_qa, ops, publishing, review_bot


@unittest.skipUnless((base.PG_BIN / "initdb").is_file() and base.shutil.which("ffmpeg"), "needs postgresql@17 and ffmpeg")
class Queue(unittest.TestCase):
    media, db_setup = base.EndToEnd.media, base.EndToEnd.setUp

    def setUp(self):
        self.db_setup()
        with self.db() as c:
            c.execute("UPDATE channels SET status='active' WHERE id='CH01'")

    def add(self, pid, decision, *actions, held=None, metadata_age="2 hours"):
        """A video the bot judged an hour ago, then (actor, action) events in order."""
        with self.db() as c:
            tid = c.execute("INSERT INTO topics (channel_id, title, normalized, status, score) VALUES ('CH01',%s,%s,'used',90) RETURNING id", (pid, pid)).fetchone()[0]
            c.execute("INSERT INTO productions (id, channel_id, topic_id, format, template, storage_path, status, updated_at, visuals) "
                      "VALUES (%s,'CH01',%s,'short-9x16','explainer','/tmp/x','awaiting_review', now() - interval '30 minutes', 'blender')", (pid, tid))
            for kind, age in (("render", "2 hours"), ("metadata", metadata_age)):
                c.execute("INSERT INTO artifacts (production_id, kind, version, path, sha256, meta, created_at) VALUES (%s,%s,1,'/x',%s,'{}', now() - %s::interval)", (pid, kind, kind + pid, age))
            c.execute("INSERT INTO bot_reviews (production_id, render_sha256, decision, confidence, reasons, notes, model, created_at) "
                      "VALUES (%s,%s,%s,1,'{}','why','m', now() - interval '1 hour')", (pid, "render" + pid, decision))
            for actor, action in (("quality-bot", f"bot_review_{decision}"), *actions):
                c.execute("INSERT INTO events (actor, entity, entity_id, action, detail) VALUES (%s,'production',%s,%s,%s)",
                          (actor, pid, action, json.dumps({"held_for_human": held})))

    def status(self, pid):
        with self.db() as c:
            return c.execute("SELECT status FROM productions WHERE id=%s", (pid,)).fetchone()[0]

    def test_unchanged_repair_is_rejected_but_an_owners_video_is_not(self):
        bot = ("quality-bot", "auto_revision")
        self.add("P-SAME", "reject", bot)
        self.add("P-REOPENED", "reject", bot, ("don", "manual_review_reopened"))
        self.add("P-OWNER", "reject", bot, ("don", "revision"))
        self.add("P-HELD", "approve", held="circuit_breaker_tripped")
        with mock.patch.object(app, "ENABLED", {"bot_review"}):
            self.assertEqual([p["production_id"] for k, p in app.feed_once()], ["P-SAME"])
        for pid in ("P-SAME", "P-REOPENED", "P-OWNER", "P-HELD"):
            review_bot.review({"production_id": pid})
        self.assertEqual([self.status(p) for p in ("P-SAME", "P-REOPENED", "P-OWNER", "P-HELD")], ["rejected"] + ["awaiting_review"] * 3)

    def test_reset_sticks_and_releases_only_what_the_breaker_held(self):
        spot = lambda want: (p for i in range(999) if multimodal_qa.should_spot_check(p := f"P-{i:04d}", 10) == want)
        plain, sampled = spot(False), next(spot(True))
        held, asked, edited, tier1 = (next(plain) for _ in range(4))
        cause = "circuit_breaker_tripped"
        self.add(held, "approve", held=cause)
        self.add(sampled, "approve", held=cause)
        self.add(asked, "approve", ("don", "review_revise"), held=cause)
        self.add(edited, "approve", held=cause, metadata_age="1 minute")
        self.add(tier1, "approve", held="tier_1_supervised")
        for i in range(20):
            self.add(f"P-BAD{i}", "reject")
        with mock.patch.object(ops, "telegram"):
            with self.db() as c:
                self.assertEqual([t["channel_id"] for t in ops.evaluate_circuit_breakers(c)], ["CH01"])
            supervised = app.update_channel_autonomy("CH01", app.AutonomyIn(reset_circuit_breaker=True, autonomy_tier=1))
            self.assertEqual(supervised["released"], [])
            out = app.update_channel_autonomy("CH01", app.AutonomyIn(reset_circuit_breaker=True, autonomy_tier=2, actor="don"))
            self.assertEqual(out["released"], [held])
            self.assertEqual(self.status(held), "approved")
            for pid in (sampled, asked, edited, tier1):
                self.assertEqual(self.status(pid), "awaiting_review")
            with self.db() as c:
                self.assertEqual(c.execute("SELECT render_sha256, metadata_sha256 FROM approvals").fetchall(), [("render" + held, "metadata" + held)])
                self.assertEqual(ops.evaluate_circuit_breakers(c), [])     # the old rejections no longer count
                c.execute("UPDATE bot_reviews SET created_at=now() + interval '1 second'")
                self.assertEqual(len(ops.evaluate_circuit_breakers(c)), 1)  # new ones still do

    def test_a_pause_ends_by_itself_unless_it_was_a_strike(self):
        spot = next(p for i in range(999) if multimodal_qa.should_spot_check(p := f"P-{i:04d}", 10))
        self.add(spot, "approve", held="tier_2_spot_check")
        self.add("P-HELD", "approve", held="circuit_breaker_tripped")
        def tick(age, strikes=0):
            with self.db() as c, mock.patch.object(ops, "telegram"):
                c.execute("UPDATE channels SET autonomy_tier=3, circuit_breaker=jsonb_build_object('tripped', true, 'tripped_at', now() - %s::interval, "
                          "'metrics', jsonb_build_object('platform_strikes', %s::int)) WHERE id='CH01'", (age, strikes))
                ops.evaluate_circuit_breakers(c)
                return c.execute("SELECT (circuit_breaker->>'tripped')::boolean FROM channels WHERE id='CH01'").fetchone()[0]
        self.assertTrue(tick("23 hours"))
        self.assertTrue(tick("9 days", strikes=1))
        self.assertEqual([self.status(p) for p in (spot, "P-HELD")], ["awaiting_review"] * 2)
        self.assertFalse(tick("25 hours"))
        self.assertEqual([self.status(p) for p in (spot, "P-HELD")], ["approved"] * 2)
        self.add("P-LATE", "approve", held="circuit_breaker_tripped")   # its review ended after the pause did
        with self.db() as c, mock.patch.object(ops, "telegram"):
            self.assertEqual(ops.evaluate_circuit_breakers(c), [])
        self.assertEqual(self.status("P-LATE"), "approved")

    def test_uploads_missed_in_an_outage_return_to_separate_posting_times(self):
        with self.db() as c:
            c.execute("UPDATE channels SET daily_quota=5 WHERE id='CH01'")
            acc = app.acc.add(c, "CH01", "youtube", "main")
        errors = {"P-NET": "URLError: <urlopen error [Errno -3] Temporary failure in name resolution>",
                  "P-AUTH": "NotConfigured: YouTube sign-in expired", "P-HALF": "TimeoutError: timed out"}
        for pid, error in errors.items():
            self.add(pid, "approve")
            with self.db() as c:
                review_bot.approve(c, pid, "render" + pid, "metadata" + pid, "ok")
                pub = c.execute("INSERT INTO publications (production_id, platform_account_id, approval_id, scheduled_for) "
                                "SELECT %s, %s, max(id), now() - interval '4 days' FROM approvals RETURNING id", (pid, acc)).fetchone()[0]
                c.execute("INSERT INTO jobs (kind, payload, status, error, finished_at) VALUES ('publish', %s, 'dead', %s, now() - interval '3 days')",
                          (json.dumps({"publication_id": pub}), error))
        with mock.patch.object(app, "ENABLED", {"publish"}), mock.patch.object(publishing.YouTube, "upload") as upload:
            jobs = [p for k, p in app.feed_once()]
            self.assertEqual(len(jobs), 2)                 # a cut-off upload may be on YouTube already: never repeated
            slots = {publishing.publish(p)["rescheduled"] for p in jobs}
        self.assertEqual(len(slots), 2)
        upload.assert_not_called()

    def test_explicit_script_is_rejected_and_a_queued_one_never_uploads_unless_a_person_approves(self):
        script, metadata, video = self.tmp / "s.txt", self.tmp / "m.json", self.tmp / "v.mp4"
        script.write_text("It let me strip myself without typing a word."); metadata.write_text('{"title": "AI"}'); video.write_bytes(b"v")
        with self.db() as c:
            acc = app.acc.add(c, "CH01", "youtube", "main")
        for pid in ("P-NEW", "P-QUEUED"):
            self.add(pid, "approve")
            with self.db() as c:
                c.execute("INSERT INTO artifacts (production_id, kind, version, path, sha256, meta) VALUES (%s,'script',1,%s,'s','{}')", (pid, str(script)))
                c.execute("UPDATE artifacts SET path=%s WHERE production_id=%s AND kind='metadata'", (str(metadata), pid))
                c.execute("UPDATE artifacts SET path=%s WHERE production_id=%s AND kind='render'", (str(video), pid))
        with self.db() as c:
            c.execute("DELETE FROM bot_reviews WHERE production_id='P-NEW'")
            review_bot.approve(c, "P-QUEUED", "renderP-QUEUED", "metadataP-QUEUED", "ok")
            pub = c.execute("INSERT INTO publications (production_id, platform_account_id, approval_id, scheduled_for) "
                            "SELECT 'P-QUEUED', %s, max(id), now() FROM approvals RETURNING id", (acc,)).fetchone()[0]
        with mock.patch.object(review_bot, "notify_bot_decision"), mock.patch.object(multimodal_qa, "inspect_production", return_value={"inspected": False}), \
                mock.patch.object(review_bot.llm, "complete") as model:
            out = review_bot.review({"production_id": "P-NEW"})
        model.assert_not_called()
        self.assertEqual((out["decision"], out["auto_revised"], self.status("P-NEW")), ("reject", None, "rejected"))

        sent = {"external_id": "x", "url": "u", "status": "processing", "sent": {}}
        with mock.patch.object(publishing.YouTube, "upload", return_value=sent) as upload, mock.patch.object(publishing, "notify_video_uploaded"), \
                mock.patch.object(app, "notify_review_decision"):
            self.assertIn("blocked", publishing.publish({"publication_id": pub}))
            upload.assert_not_called()
            self.assertEqual(self.status("P-QUEUED"), "awaiting_review")
            app.review("P-QUEUED", app.ReviewIn(decision="approve", reviewer="don", notes="fine"))
            app.retry_publication(pub, "don")
            self.assertEqual(publishing.publish({"publication_id": pub})["status"], "processing")


if __name__ == "__main__":
    unittest.main()
