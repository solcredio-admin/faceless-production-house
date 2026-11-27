import unittest
from datetime import datetime
from zoneinfo import ZoneInfo
from publishing import next_slot

UTC, MNL = ZoneInfo("UTC"), ZoneInfo("Asia/Manila")


class Slots(unittest.TestCase):
    def test_today_if_lead_allows(self):
        now = datetime(2026, 11, 28, 8, 0, tzinfo=UTC)          # 16:00 Manila
        self.assertEqual(next_slot(now, ["18:00"], "Asia/Manila", [], 1), datetime(2026, 11, 28, 18, 0, tzinfo=MNL))

    def test_tomorrow_when_too_close_or_taken(self):
        now = datetime(2026, 11, 28, 9, 45, tzinfo=UTC)          # 17:45 Manila: inside the 30-min lead
        self.assertEqual(next_slot(now, ["18:00"], "Asia/Manila", [], 1).day, 29)
        taken = [datetime(2026, 11, 29, 18, 0, tzinfo=MNL)]
        self.assertEqual(next_slot(now, ["18:00"], "Asia/Manila", taken, 1).day, 30)

    def test_daily_quota_with_two_times(self):
        now = datetime(2026, 11, 28, 0, 0, tzinfo=UTC)           # 08:00 Manila
        taken = [datetime(2026, 11, 28, 12, 0, tzinfo=MNL)]
        self.assertEqual(next_slot(now, ["12:00", "18:00"], "Asia/Manila", taken, 2), datetime(2026, 11, 28, 18, 0, tzinfo=MNL))
        self.assertEqual(next_slot(now, ["12:00", "18:00"], "Asia/Manila", taken, 1).day, 29)


if __name__ == "__main__":
    unittest.main()
