import unittest
from unittest import mock

import notifications


class TelegramNotifications(unittest.TestCase):
    @mock.patch("notifications.telegram")
    def test_only_final_bot_decisions_notify(self, telegram):
        for decision in ("approve", "reject"):
            notifications.notify_bot_decision(
                "P-2026-0001", "History", "Ancient Rome",
                {"decision": decision, "confidence": 0.95, "notes": "Strong evidence."},
            )
        notifications.notify_bot_decision(
            "P-2026-0002", "History", "Ancient Greece",
            {"decision": "abstain", "confidence": 0.4, "notes": "Needs human review."},
        )

        self.assertEqual(telegram.call_count, 2)
        self.assertIn("APPROVE", telegram.call_args_list[0].args[0])
        self.assertIn("REJECT", telegram.call_args_list[1].args[0])

    @mock.patch("notifications.telegram")
    def test_uploaded_notification_includes_destination_and_link(self, telegram):
        notifications.notify_video_uploaded(
            "P-2026-0001", "History", "youtube", "Main", "Ancient Rome", "https://youtube.com/shorts/abc",
        )

        text = telegram.call_args.args[0]
        self.assertIn("youtube / Main", text)
        self.assertIn("Ancient Rome", text)
        self.assertIn("https://youtube.com/shorts/abc", text)


if __name__ == "__main__":
    unittest.main()
