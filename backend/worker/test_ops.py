import unittest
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


if __name__ == "__main__":
    unittest.main()
