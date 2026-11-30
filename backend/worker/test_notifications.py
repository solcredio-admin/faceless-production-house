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

    @mock.patch("notifications.telegram")
    def test_human_final_decisions_notify_with_context(self, telegram):
        notifications.notify_review_decision(
            "P-2026-0001", "History", "Ancient Rome", "approve", "Alice", ["good_pacing"], "Clear narration.",
        )
        self.assertIn("APPROVE by Alice", telegram.call_args.args[0])
        self.assertIn("good_pacing", telegram.call_args.args[0])
        notifications.notify_review_decision(
            "P-2026-0002", "History", "Ancient Greece", "reject", "Alice", ["factual_error"], None,
        )
        self.assertIn("REJECT by Alice", telegram.call_args.args[0])
        calls = telegram.call_count
        self.assertFalse(notifications.notify_review_decision(
            "P-2026-0003", "History", "Ancient Egypt", "revise", "Alice",
        ))
        self.assertEqual(telegram.call_count, calls)


if __name__ == "__main__":
    unittest.main()
