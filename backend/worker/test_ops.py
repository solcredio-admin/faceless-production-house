import unittest
from datetime import datetime, timedelta, timezone
from unittest import mock

import ops
from ops import transitions, render_text

S = {"videos_ready": 9, "waiting": 7, "in_production": 30, "approved": 2, "revise": 1, "rejected": 3,
     "reasons": [["weak_hook", 2], ["visuals", 1]], "qa_calibrations": 1, "topics_added": 80, "published": 0,
     "nas": {"review_gb": 1.234, "approved_gb": 0.2}, "paid_ai_usd": 0.0}


class Alerts(unittest.TestCase):
    def test_open_once_and_resolve(self):
        o, r = transitions({"llm": "down", "disk_local": None}, set())
        self.assertEqual((o, r), ({"llm": "down"}, []))
        o, r = transitions({"llm": "down", "disk_local": None}, {"llm"})
        self.assertEqual((o, r), ({}, []))                       # no repeat while still open
        o, r = transitions({"llm": None}, {"llm"})
        self.assertEqual((o, r), ({}, ["llm"]))                  # all-clear once


class Report(unittest.TestCase):
    def test_text_has_the_numbers_and_link(self):
        t = render_text("daily", "2026-11-28", S)
        for part in ("Ready for review: 9", "2 approved, 1 revise, 3 rejected", "weak hook x2", "review 1.2 GB", "$0.00", "/review"):
            self.assertIn(part, t)
        self.assertNotIn("—", t)


class WatchdogStall(unittest.TestCase):
    def _run(self, *, rendering=False, subs_on=True, paused=False, last_h=5.0):
        class Cur:
            def __init__(self, row): self._row = row
            def fetchone(self): return self._row
            def __iter__(self): return iter([])

        class FakeConn:
            def execute(self, sql, params=None):
                if "key='nas_usage'" in sql: return Cur(None)
                if "key='storage'" in sql: return Cur(({"review_cap_gb": 50, "min_free_pct": 10},))
                if "status='dead'" in sql: return Cur((0,))
                if "FROM channels WHERE status='active'" in sql: return Cur((1,))
                if "action='awaiting_review'" in sql: return Cur((last_h,))
                if "kind='render' AND status='running'" in sql: return Cur((rendering,))
                if "FROM workers WHERE" in sql: return Cur(None)
                if "pu.status='uploading'" in sql: return Cur((0,))
                return Cur(None)

        until = datetime.now(timezone.utc) + timedelta(hours=1) if paused else None
        with mock.patch.object(ops.shutil, "disk_usage", return_value=mock.Mock(free=50e9)), \
             mock.patch.object(ops, "_probe", return_value=True), \
             mock.patch.object(ops, "_signed_out", return_value=[]), \
             mock.patch.object(ops.llm, "bridge_url", return_value="http://bridge"), \
             mock.patch.object(ops.llm, "cli_subs_enabled", return_value=subs_on), \
             mock.patch.object(ops.budget, "paused_until", return_value=until):
            return ops.checks(FakeConn(), {"local_min_free_gb": 10, "stall_hours": 3})["pipeline_stall"]

    def test_stall_suppressed_while_rendering_or_paused(self):
        self.assertIsNotNone(self._run(last_h=5.0))
        self.assertIsNone(self._run(last_h=5.0, rendering=True))
        self.assertIsNone(self._run(last_h=5.0, paused=True))
        self.assertIsNone(self._run(last_h=5.0, subs_on=False))


if __name__ == "__main__":
    unittest.main()
