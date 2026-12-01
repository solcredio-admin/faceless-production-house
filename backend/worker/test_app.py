import os
import unittest
from contextlib import nullcontext
from unittest import mock

os.environ.setdefault("DATABASE_URL", "postgresql://localhost/fphouse")
os.environ.setdefault("WORKER_TOKEN", "test-token")

import app


class RetryTiming(unittest.TestCase):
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
