import json
import unittest
from contextlib import nullcontext
from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock
from zoneinfo import ZoneInfo

import publishing
from publishing import next_slot

UTC, MNL = ZoneInfo("UTC"), ZoneInfo("Asia/Manila")


class SlotProblems(unittest.TestCase):
    now = datetime(2026, 11, 28, 0, 0, tzinfo=UTC)

    def test_past_and_inside_lead_refused(self):
        self.assertTrue(publishing.slot_problems(self.now, datetime(2026, 11, 27, 0, 0, tzinfo=UTC), []))
        self.assertTrue(publishing.slot_problems(self.now, datetime(2026, 11, 28, 0, 10, tzinfo=UTC), []))

    def test_too_close_to_another_post_refused(self):
        taken = [datetime(2026, 11, 28, 6, 0, tzinfo=UTC)]
        self.assertTrue(publishing.slot_problems(self.now, datetime(2026, 11, 28, 6, 20, tzinfo=UTC), taken))

    def test_valid_time_passes(self):
        taken = [datetime(2026, 11, 28, 6, 0, tzinfo=UTC)]
        self.assertEqual(publishing.slot_problems(self.now, datetime(2026, 11, 28, 7, 0, tzinfo=UTC), taken), [])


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

    def test_approval_volume_fills_five_distinct_slots_then_next_day(self):
        now = datetime(2026, 11, 28, 0, 0, tzinfo=UTC)
        times = ["09:00", "12:00", "15:00", "18:00", "21:00"]
        taken = []
        for time in times:
            slot = next_slot(now, times, "Asia/Manila", taken, 5)
            self.assertEqual(slot.strftime("%H:%M"), time)
            taken.append(slot)
        self.assertEqual(
            next_slot(now, times, "Asia/Manila", taken, 5),
            datetime(2026, 11, 29, 9, 0, tzinfo=MNL),
        )
        self.assertEqual(next_slot(now, times, "Asia/Manila", [], 1).strftime("%H:%M"), "09:00")

    def test_daily_quota_is_limited_to_one_through_five(self):
        now = datetime(2026, 11, 28, 0, 0, tzinfo=UTC)
        for quota in (0, 6):
            with self.assertRaisesRegex(ValueError, "between 1 and 5"):
                next_slot(now, ["09:00"], "Asia/Manila", [], quota)


class PublishNotifications(unittest.TestCase):
    def publish(self, platform, approver="quality-bot", account_settings=None):
        with TemporaryDirectory() as directory:
            video = Path(directory) / "video.mp4"
            metadata = Path(directory) / "metadata.json"
            video.write_bytes(b"video")
            metadata.write_text(json.dumps({"title": "Test upload"}))

            connection = mock.Mock()

            def execute(query, params=None):
                if query.startswith("SELECT pu.production_id"):
                    row = ("P-2026-0001", "scheduled", platform, "cred", account_settings or {},
                           "render", "metadata", "History", "Main", approver)
                    return mock.Mock(fetchone=mock.Mock(return_value=row))
                if query.startswith("SELECT pu.platform_account_id"):   # not late
                    return mock.Mock(fetchone=mock.Mock(return_value=None))
                if query.startswith("SELECT DISTINCT ON"):
                    return mock.Mock(fetchall=mock.Mock(return_value=[("render", "render"), ("metadata", "metadata")]))
                if query.startswith("SELECT path FROM artifacts"):
                    return mock.Mock(fetchone=mock.Mock(return_value=None))
                if query.startswith("SELECT value FROM settings"):
                    return mock.Mock(fetchone=mock.Mock(return_value=({"youtube": {"privacy": "private"}},)))
                return mock.Mock()

            connection.execute.side_effect = execute
            adapter = mock.Mock()
            adapter.upload.return_value = {
                "external_id": "video-id", "url": "https://example.test/video", "status": "processing", "sent": {},
            }
            with (
                mock.patch.object(publishing, "db", return_value=nullcontext(connection)),
                mock.patch.object(publishing, "latest", side_effect=lambda _, __, kind: (video if kind in ("render", "script") else metadata, {})),
                mock.patch.dict(publishing.ADAPTERS, {platform: adapter}),
                mock.patch.object(publishing, "notify_video_uploaded") as notify,
            ):
                result = publishing.publish({"publication_id": 1})
            return result, notify, adapter

    def test_real_upload_notifies(self):
        result, notify, _ = self.publish("youtube")
        self.assertEqual(result["status"], "processing")
        notify.assert_called_once_with(
            "P-2026-0001", "History", "youtube", "Main", "Test upload", "https://example.test/video",
        )

    def test_dry_run_does_not_notify(self):
        result, notify, _ = self.publish("dryrun")
        self.assertEqual(result["status"], "processing")
        notify.assert_not_called()

    def test_bot_approval_defaults_youtube_to_public(self):
        _, _, adapter = self.publish("youtube", approver="quality-bot")
        self.assertEqual(adapter.upload.call_args.args[3]["privacy"], "public")

    def test_manual_approval_keeps_private_default_and_account_override(self):
        _, _, manual_adapter = self.publish("youtube", approver="admin")
        _, _, override_adapter = self.publish("youtube", approver="quality-bot", account_settings={"privacy": "unlisted"})
        self.assertEqual(manual_adapter.upload.call_args.args[3]["privacy"], "private")
        self.assertEqual(override_adapter.upload.call_args.args[3]["privacy"], "unlisted")


if __name__ == "__main__":
    unittest.main()


class SignedOut(unittest.TestCase):
    def test_expired_token_says_to_reconnect(self):
        import io, json, tempfile, urllib.error
        from unittest import mock
        import publishing
        err = urllib.error.HTTPError("u", 400, "Bad Request", {}, io.BytesIO(b'{"error":"invalid_grant"}'))
        with tempfile.TemporaryDirectory() as d:
            open(f"{d}/youtube-X.json", "w").write(json.dumps({"refresh_token": "t"}))
            with mock.patch.object(publishing, "SECRETS", d), mock.patch("accounts.app_keys", return_value={"client_id": "a", "client_secret": "b"}), \
                    mock.patch.object(publishing, "_json", side_effect=err):
                with self.assertRaisesRegex(publishing.NotConfigured, "reconnect"):
                    publishing.YouTube().token({"credential_ref": "youtube-X"})


class Thumbnail(unittest.TestCase):
    def test_a_refused_thumbnail_never_fails_the_upload(self):
        from unittest import mock
        import publishing
        with mock.patch.object(publishing.subprocess, "run", side_effect=OSError("no ffmpeg")):
            self.assertEqual(publishing.YouTube().set_thumbnail("t", "v", "/x.png"), "skipped: OSError")
        self.assertEqual(publishing.YouTube().set_thumbnail("t", "v", None), "none")
