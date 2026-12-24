"""The review queue empties itself: unchanged repairs are rejected, a breaker reset sticks and releases what it held."""
import json, unittest
from unittest import mock

import test_curated as base
import app, multimodal_qa, ops, review_bot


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
            c.execute("INSERT INTO productions (id, channel_id, topic_id, format, template, storage_path, status, updated_at) "
                      "VALUES (%s,'CH01',%s,'short-9x16','explainer','/tmp/x','awaiting_review', now() - interval '30 minutes')", (pid, tid))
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


if __name__ == "__main__":
    unittest.main()
