import os
import unittest
from contextlib import nullcontext
from unittest import mock

os.environ.setdefault("DATABASE_URL", "postgresql://localhost/fphouse")
os.environ.setdefault("WORKER_TOKEN", "test-token")

import app


class RetryTiming(unittest.TestCase):
    def test_quality_bot_waits_five_minutes_after_entering_review(self):
        query = next(sql for kind, sql in app.STAGES if kind == "bot_review")
        self.assertIn("p.updated_at <= now() - interval '5 minutes'", query)

    def test_rejected_productions_sort_by_updated_time_and_return_relative_video_path(self):
        connection = mock.Mock()
        connection.execute.return_value.fetchall.return_value = [
            ("P-2026-0001", "CH01", "Topic", "rejected", "story", "question", None,
             "/work/projects/P-2026-0001", None, "/work/projects/P-2026-0001/render/video.mp4", "auto"),
            ("P-2026-0002", "CH02", "Other topic", "awaiting_review", "explainer", "imagine", None,
             "/work/projects/P-2026-0002", None, "/outside/video.mp4", "video"),
        ]
        with mock.patch.object(app.pool, "connection", return_value=nullcontext(connection)):
            productions = app.productions(status="rejected")

        statement, params = connection.execute.call_args.args
        self.assertIn("CASE WHEN p.status='rejected' THEN p.updated_at", statement)
        self.assertEqual(params, ("rejected", "rejected", 50))
        self.assertEqual(productions[0]["video"], "render/video.mp4")
        self.assertIsNone(productions[1]["video"])

    def test_failed_attempt_is_queued_immediately(self):
        connection = mock.Mock()
        with (
            mock.patch.object(app.pool, "connection", return_value=nullcontext(connection)),
            mock.patch.object(app, "event"),
            mock.patch.object(app, "notify") as notify,
        ):
            app.finish({"id": 31, "kind": "assets", "attempts": 1, "max_attempts": 3}, False,
                       error="temporary", worker="runner")

        statement, params = connection.execute.call_args.args
        self.assertIn("run_after=now()", statement)
        self.assertNotIn("make_interval", statement)
        self.assertEqual(params, ("queued", "temporary", False, 31))
        notify.assert_not_called()

    def test_exhausted_job_still_enters_dead_letter(self):
        connection = mock.Mock()
        with (
            mock.patch.object(app.pool, "connection", return_value=nullcontext(connection)),
            mock.patch.object(app, "event"),
            mock.patch.object(app, "notify") as notify,
        ):
            app.finish({"id": 32, "kind": "assets", "attempts": 3, "max_attempts": 3}, False,
                       error="permanent", worker="runner")

        _, params = connection.execute.call_args.args
        self.assertEqual(params, ("dead", "permanent", True, 32))
        notify.assert_called_once()


if __name__ == "__main__":
    unittest.main()


class ReworkTargetTest(unittest.TestCase):
    def test_qa_failures_go_back_to_a_stage_that_changes_the_input(self):
        self.assertEqual(app.rework_target("video_qa", 0), "tts")
        self.assertEqual(app.rework_target("subtitles", 1), "tts")
        self.assertEqual(app.rework_target("assets", 0), "storyboard")
        self.assertEqual(app.rework_target("script", 2), "scripting")
        self.assertEqual(app.rework_target("render", 0), "assets")  # never straight back to a render with no footage

    def test_bad_frames_get_new_footage_not_new_narration(self):
        self.assertEqual(app.rework_target("video_qa", 0, "media QA failed: ['no_black_frames'] {}"), "storyboard")
        self.assertEqual(app.rework_target("video_qa", 0, "media QA failed: ['loudness'] {'max_freeze_s': 0}"), "tts")

    def test_gives_up_after_max_reworks_so_the_slot_frees(self):
        self.assertEqual(app.rework_target("video_qa", app.MAX_REWORKS), "failed")

    def test_every_healed_stage_has_a_status_the_feeder_queues(self):
        fed = {sql.split("status='")[1].split("'")[0] for kind, sql in app.STAGES if "FROM productions WHERE status='" in sql}
        self.assertEqual(set(app.STAGE_STATUS), set(app.REWORK))
        self.assertTrue(set(app.REWORK.values()) <= fed, set(app.REWORK.values()) - fed)


class ResetProtocolTest(unittest.TestCase):
    def test_resets_only_when_healing_keeps_failing_and_nothing_reaches_review(self):
        self.assertTrue(app.should_reset(app.RESET_AFTER_FAILS, 0, False))
        self.assertFalse(app.should_reset(app.RESET_AFTER_FAILS - 1, 0, False))
        self.assertFalse(app.should_reset(10, 1, False))   # something still gets through: keep healing
        self.assertFalse(app.should_reset(10, 0, True))    # at most once per window

    def test_awaiting_review_counts_as_finished_for_the_reset(self):
        self.assertIn("awaiting_review", app.IN_FLIGHT_DONE)
