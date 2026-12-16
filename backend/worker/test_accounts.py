import json, os, stat, tempfile, unittest
from pathlib import Path
from unittest import mock

import accounts


class Secrets(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        mock.patch.object(accounts, "SECRETS", self.dir).start()
        self.addCleanup(mock.patch.stopall)

    def test_app_keys_saved_private_and_read_back(self):
        accounts.save_app_keys("youtube", " id-123 ", " shh ")
        p = self.dir / "apps" / "youtube.json"
        self.assertEqual(stat.S_IMODE(p.stat().st_mode), 0o600)
        self.assertEqual(accounts.app_keys("youtube"), {"client_id": "id-123", "client_secret": "shh"})

    def test_unknown_platform_refused(self):
        with self.assertRaises(ValueError):
            accounts.save_app_keys("../etc", "a", "b")
        with self.assertRaises(ValueError):
            accounts.save_app_keys("dryrun", "a", "b")

    def test_env_fallback_for_youtube(self):
        with mock.patch.dict(os.environ, {"YOUTUBE_CLIENT_ID": "env-id", "YOUTUBE_CLIENT_SECRET": "env-s"}):
            self.assertEqual(accounts.app_keys("youtube")["client_id"], "env-id")
        self.assertIsNone(accounts.app_keys("tiktok"))

    def test_expired_state_is_refused(self):
        c = mock.Mock()
        c.execute.return_value.fetchone.return_value = None      # no live state row
        with self.assertRaises(ValueError):
            accounts.finish_connect(c, "stale", "code")

    def test_finish_connect_writes_token_file(self):
        accounts.save_app_keys("youtube", "cid", "csecret")
        rows = iter([(7,), ("youtube", "youtube-CH01-7")])
        c = mock.Mock()
        c.execute.return_value.fetchone.side_effect = lambda: next(rows)
        replies = iter([{"refresh_token": "r1", "access_token": "a1"}, {"items": [{"id": "UC1", "snippet": {"title": "Signal"}}]}])
        http = lambda req, timeout: mock.Mock(read=lambda: json.dumps(next(replies)).encode())
        out = accounts.finish_connect(c, "s", "code", http=http)
        self.assertEqual(out, {"id": 7, "title": "Signal"})
        saved = json.loads((self.dir / "youtube-CH01-7.json").read_text())
        self.assertEqual(saved["refresh_token"], "r1")
        self.assertEqual(stat.S_IMODE((self.dir / "youtube-CH01-7.json").stat().st_mode), 0o600)


if __name__ == "__main__":
    unittest.main()


class ShortVideoPlatforms(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        mock.patch.object(accounts, "SECRETS", self.dir).start()
        self.addCleanup(mock.patch.stopall)
        accounts.save_app_keys("tiktok", "ck", "cs")
        accounts.save_app_keys("instagram", "ik", "is")

    def connect(self, platform, ref, replies):
        rows = iter([(7,), (platform, ref)])
        c = mock.Mock()
        c.execute.return_value.fetchone.side_effect = lambda: next(rows)
        it = iter(replies)
        return accounts.finish_connect(c, "s", "code", http=lambda req, timeout: mock.Mock(read=lambda: json.dumps(next(it)).encode()))

    def test_sign_in_urls_use_each_platforms_own_parameters(self):
        c = mock.Mock()
        c.execute.return_value.fetchone.return_value = ("tiktok",)
        url = accounts.start_connect(c, 1)
        self.assertIn("client_key=ck", url)
        self.assertIn("scope=user.info.basic%2Cvideo.publish", url)
        c.execute.return_value.fetchone.return_value = ("instagram",)
        self.assertIn("client_id=ik", accounts.start_connect(c, 1))

    def test_tiktok_connect_stores_tokens_privately(self):
        out = self.connect("tiktok", "tiktok-CH-7", [{"access_token": "a", "refresh_token": "r", "expires_in": 86400, "open_id": "o1"},
                                                       {"data": {"user": {"open_id": "o1", "display_name": "Signal"}}}])
        self.assertEqual(out, {"id": 7, "title": "Signal"})
        saved = json.loads((self.dir / "tiktok-CH-7.json").read_text())
        self.assertEqual((saved["refresh_token"], saved["channel_id"]), ("r", "o1"))
        self.assertEqual(stat.S_IMODE((self.dir / "tiktok-CH-7.json").stat().st_mode), 0o600)

    def test_instagram_connect_trades_for_a_long_lived_token(self):
        out = self.connect("instagram", "instagram-CH-7", [{"access_token": "short", "user_id": 99},
                                                           {"access_token": "long", "expires_in": 5184000},
                                                           {"user_id": "99", "username": "signal"}])
        self.assertEqual(out, {"id": 7, "title": "signal"})
        self.assertEqual(json.loads((self.dir / "instagram-CH-7.json").read_text())["access_token"], "long")

    def test_a_refused_code_says_why(self):
        with self.assertRaisesRegex(ValueError, "invalid_grant"):
            self.connect("tiktok", "tiktok-CH-7", [{"error": "invalid_grant"}])


class Posting(unittest.TestCase):
    def setUp(self):
        import publishing
        self.p = publishing
        self.dir = Path(tempfile.mkdtemp())
        for m, v in ((accounts, "SECRETS"), (publishing, "SECRETS")):
            mock.patch.object(m, v, self.dir if m is accounts else str(self.dir)).start()
        self.addCleanup(mock.patch.stopall)
        accounts.save_app_keys("tiktok", "ck", "cs")
        accounts.save_app_keys("instagram", "ik", "is")
        import time
        (self.dir / "tt.json").write_text(json.dumps({"access_token": "tok", "refresh_token": "r", "expires_at": time.time() + 3600}))
        (self.dir / "ig.json").write_text(json.dumps({"access_token": "tok", "channel_id": "99", "expires_at": time.time() + 40 * 86400}))
        self.video = self.dir / "v.mp4"
        self.video.write_bytes(b"x" * 100)
        self.sent = []

    def fake(self, replies):
        it = iter(replies)
        def _json(req, timeout=60):
            self.sent.append((req.get_method(), req.full_url, dict(req.header_items()), req.data))
            return next(it), {}
        return mock.patch.object(self.p, "_json", _json)

    def test_tiktok_posts_privately_by_default_and_sends_the_file(self):
        meta = {"title": "Hi", "hashtags": ["#a"], "synthetic_media_disclosure": True}
        with self.fake([{"data": {"publish_id": "P1", "upload_url": "https://up/x"}, "error": {"code": "ok"}}, {}]):
            out = self.p.TikTok().upload(self.video, meta, {"credential_ref": "tt"}, {})
        init = json.loads(self.sent[0][3])
        self.assertEqual((init["post_info"]["privacy_level"], init["post_info"]["is_aigc"], init["post_info"]["title"]), ("SELF_ONLY", True, "Hi #a"))
        self.assertEqual((init["source_info"]["video_size"], init["source_info"]["total_chunk_count"]), (100, 1))
        self.assertEqual(self.sent[1][2]["Content-range"], "bytes 0-99/100")
        self.assertEqual((out["external_id"], out["status"]), ("P1", "processing"))

    def test_tiktok_refusal_and_status(self):
        with self.fake([{"error": {"code": "spam_risk", "message": "too many posts"}}]):
            with self.assertRaisesRegex(RuntimeError, "spam_risk"):
                self.p.TikTok().upload(self.video, {"title": "Hi"}, {"credential_ref": "tt"}, {})
        for status, want in (("PUBLISH_COMPLETE", "published"), ("FAILED", "failed"), ("PROCESSING_UPLOAD", "processing")):
            with self.fake([{"data": {"status": status}, "error": {"code": "ok"}}]):
                self.assertEqual(self.p.TikTok().verify("P1", {"credential_ref": "tt"})["status"], want)

    def test_instagram_refuses_to_go_public_by_accident(self):
        for privacy in (None, "private", "unlisted"):
            with self.assertRaises(self.p.NotConfigured):
                self.p.Instagram().upload(self.video, {"title": "Hi"}, {"credential_ref": "ig"}, {"privacy": privacy})

    def test_instagram_uploads_then_publishes_once_processed(self):
        with self.fake([{"id": "C1"}, {"success": True}]):
            out = self.p.Instagram().upload(self.video, {"title": "Hi", "description": "d", "hashtags": ["#a"]}, {"credential_ref": "ig"}, {"privacy": "public"})
        self.assertEqual(out["external_id"], "C1")
        self.assertIn("media_type=REELS", self.sent[0][3].decode())
        self.assertEqual(self.sent[1][2]["Offset"], "0")
        with self.fake([{"status_code": "IN_PROGRESS"}]):
            self.assertEqual(self.p.Instagram().verify("C1", {"credential_ref": "ig"}), {"status": "processing"})
        with self.fake([{"status_code": "FINISHED"}, {"id": "M1"}, {"permalink": "https://instagram.com/reel/abc"}]):
            self.assertEqual(self.p.Instagram().verify("C1", {"credential_ref": "ig"}), {"status": "published", "url": "https://instagram.com/reel/abc"})
        with self.fake([{"status_code": "ERROR"}, {"status": "bad codec"}]):
            self.assertEqual(self.p.Instagram().verify("C1", {"credential_ref": "ig"})["status"], "failed")
