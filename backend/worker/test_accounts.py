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
