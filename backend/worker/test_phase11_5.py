import json, os, sys, tempfile, unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))

import llm
import render
import style_from_reference as sfr


class _FakeConn:
    def __init__(self, cfg, cli_subs_enabled=True):
        self.cfg = cfg
        self.cli_subs_enabled = cli_subs_enabled
        self.calls = []

    def execute(self, sql, params=()):
        self.calls.append((sql, params))
        if "key='cli_subs'" in sql:
            return mock.MagicMock(fetchone=lambda: ("true" if self.cli_subs_enabled else "false",))
        if "FROM settings" in sql:
            return mock.MagicMock(fetchone=lambda: (self.cfg,))
        return mock.MagicMock()

    def commit(self):
        pass


class Phase115Tests(unittest.TestCase):
    def test_llm_uses_cli_bridge_then_falls_back_to_local(self):
        cfg = {"provider": "openai", "base_url": "http://llm:8080/v1", "model": "qwen3-4b"}
        conn = _FakeConn(cfg)

        class _Resp:
            def __init__(self, payload):
                self._b = json.dumps(payload).encode()

            def read(self):
                return self._b

            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

        # 1) CLI bridge succeeds
        with mock.patch.dict(os.environ, {"CLI_BRIDGE_URL": "http://10.251.30.1:8765"}), \
             mock.patch("llm.urllib.request.urlopen", return_value=_Resp({"text": "ok-cli", "usage": {"provider": "agy-cli", "model": "gemini-4"}})):
            text, u = llm.complete(conn, "writer", [{"role": "user", "content": "hi"}], task="script_revision")
        self.assertEqual(text, "ok-cli")
        self.assertEqual(u["provider"], "agy-cli")

        # 2) CLI bridge fails (e.g. both subscriptions exhausted -> 503) -> falls back to local llama.cpp
        with mock.patch.dict(os.environ, {"CLI_BRIDGE_URL": "http://10.251.30.1:8765"}), \
             mock.patch("llm.urllib.request.urlopen", side_effect=[RuntimeError("503 limit"), _Resp({"choices": [{"message": {"content": "ok-local"}}], "usage": {"prompt_tokens": 5, "completion_tokens": 2}})]):
            text2, u2 = llm.complete(conn, "writer", [{"role": "user", "content": "hi"}], task="script_revision")
        self.assertEqual(text2, "ok-local")
        self.assertEqual(u2["provider"], "http://llm:8080/v1")

        # 3) Global kill switch OFF (settings.cli_subs = false) -> skips CLI bridge completely and goes straight to local LLM
        conn_off = _FakeConn(cfg, cli_subs_enabled=False)
        with mock.patch.dict(os.environ, {"CLI_BRIDGE_URL": "http://10.251.30.1:8765"}), \
             mock.patch("llm.urllib.request.urlopen", return_value=_Resp({"choices": [{"message": {"content": "ok-killed"}}], "usage": {"prompt_tokens": 3, "completion_tokens": 1}})) as opener:
            text3, u3 = llm.complete(conn_off, "writer", [{"role": "user", "content": "hi"}], task="script_revision")
        self.assertEqual(text3, "ok-killed")
        self.assertEqual(u3["provider"], "http://llm:8080/v1")
        self.assertEqual(opener.call_count, 1)  # never called CLI bridge at all

    def test_local_writer_gets_the_plain_script_format(self):
        import production
        on, off = _FakeConn({}), _FakeConn({}, cli_subs_enabled=False)
        with mock.patch.dict(os.environ, {"CLI_BRIDGE_URL": "http://10.251.30.1:8765"}):
            self.assertTrue(production.structured_fits(on, "writer"))
            self.assertFalse(production.structured_fits(off, "writer"))
            self.assertTrue(production.structured_fits(off, "claude"))
        with mock.patch.dict(os.environ, {"CLI_BRIDGE_URL": ""}):
            self.assertFalse(production.structured_fits(on, "writer"))

    def test_style_from_reference_video_md_and_llm_fallback(self):
        a = {
            "width": 1080, "height": 1920, "duration_s": 12.0, "has_audio": True,
            "cuts": 3, "cuts_per_minute": 15.0, "shot_lengths": [3.0, 4.0, 5.0],
            "shots_detail": [{"shot": 1, "start_s": 0.0, "end_s": 3.0, "duration_s": 3.0, "transition_in": "start", "camera_move": "push-in", "avg_luma": 0.4}],
            "transitions": sfr.collections.Counter({"cut": 3}),
            "motion": sfr.collections.Counter({"push-in": 2}),
            "palette": {"bg": "#101018", "text": "#ffffff", "accent": "#ff5500", "secondary": "#334455"},
            "clusters": [("#101018", 0.7)], "text": None, "loudness": {"integrated_lufs": -14.0},
            "transients_per_10s": 4.0, "transients_on_cuts": 2,
        }
        md = sfr.video_md("https://example.com/ref", a)
        self.assertIn("# VIDEO.md", md)
        self.assertIn("push-in", md)

        # LLM raises -> deterministic fallback still passes schema
        st, summary = sfr.draft_style("ref-test", a, md, llm_fn=lambda *_: (_ for _ in ()).throw(RuntimeError("down")))
        self.assertEqual(st["id"], "ref-test")
        self.assertIsNone(summary)

    def test_footage_filter_adds_directed_camera_motion(self):
        f0 = render.footage_filter("/tmp/a.mp4", 1, 1080, 1920, 30, shot=0, dur_s=2.5)
        f1 = render.footage_filter("/tmp/a.mp4", 2, 1080, 1920, 30, shot=1, dur_s=2.0)
        self.assertIn("vignette=PI/6", f0)
        self.assertIn("min(1\\,t/2.50)", f0)
        self.assertIn("min(1\\,t/2.00)", f1)
        self.assertNotEqual(f0, f1)


if __name__ == "__main__":
    unittest.main()
