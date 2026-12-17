import json, os, sys, unittest
from pathlib import Path
from types import SimpleNamespace as NS
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import claude_cli

MSGS = [{"role": "system", "content": "Be brief."}, {"role": "user", "content": "Say ok."}]
SCHEMA = {"type": "object", "required": ["ok"], "properties": {"ok": {"type": "boolean"}}}


class Failover(unittest.TestCase):
    def setUp(self):
        import itertools
        claude_cli._cooldown_until["claude"] = 0.0
        claude_cli._cooldown_until["agy"] = 0.0
        claude_cli._rr = itertools.cycle(("claude", "agy"))

    def test_uses_claude_first_when_ordered(self):
        ok_claude = NS(returncode=0, stderr="", stdout=json.dumps({"structured_output": {"ok": True}, "usage": {"input_tokens": 10, "output_tokens": 5}}))
        with mock.patch.dict(os.environ, {"LLM_CLI_ORDER": "claude,agy"}), mock.patch("claude_cli.subprocess.run", return_value=ok_claude) as run:
            text, usage = claude_cli.complete(None, "claude", MSGS, schema=SCHEMA)
        self.assertEqual(json.loads(text), {"ok": True})
        self.assertEqual(usage["provider"], "claude-code-cli")
        self.assertEqual(run.call_count, 1)

    def test_falls_over_to_agy_when_claude_hits_limit_and_cools_down(self):
        limit_claude = NS(returncode=1, stderr="You've hit your usage limit for Claude Pro. Try again later.", stdout="")
        ok_agy = NS(returncode=0, stderr="", stdout=json.dumps({"status": "SUCCESS", "structured_output": {"ok": True},
                                                                "usage": {"input_tokens": 100, "output_tokens": 12}}))
        with mock.patch.dict(os.environ, {"LLM_CLI_ORDER": "claude,agy"}), mock.patch("claude_cli.subprocess.run", side_effect=[limit_claude, ok_agy, ok_agy]) as run:
            text1, u1 = claude_cli.complete(None, "claude", MSGS, schema=SCHEMA)
            # Second call should skip Claude while it is in cooldown and go straight to agy.
            text2, u2 = claude_cli.complete(None, "claude", MSGS, schema=SCHEMA)
        self.assertEqual(json.loads(text1), {"ok": True})
        self.assertEqual(json.loads(text2), {"ok": True})
        self.assertEqual((u1["provider"], u2["provider"]), ("agy-cli", "agy-cli"))
        self.assertEqual(run.call_count, 3)  # 1 failed claude + 1 agy failover + 1 direct agy during cooldown

    def test_default_roundrobin_alternates_both_subscriptions(self):
        ok_claude = NS(returncode=0, stderr="", stdout=json.dumps({"structured_output": {"ok": True}, "usage": {}}))
        ok_agy = NS(returncode=0, stderr="", stdout=json.dumps({"status": "SUCCESS", "structured_output": {"ok": True}, "usage": {}}))

        def fake_run(cmd, **_):
            return ok_agy if "agy" in Path(cmd[0]).name else ok_claude

        env = {k: v for k, v in os.environ.items() if k != "LLM_CLI_ORDER"}
        with mock.patch.dict(os.environ, env, clear=True), mock.patch("claude_cli.subprocess.run", side_effect=fake_run):
            _, u1 = claude_cli.complete(None, "claude", MSGS, schema=SCHEMA)
            _, u2 = claude_cli.complete(None, "claude", MSGS, schema=SCHEMA)
        self.assertEqual((u1["provider"], u2["provider"]), ("claude-code-cli", "agy-cli"))

    def test_limit_only_mode_does_not_failover_on_non_limit_error(self):
        bad = NS(returncode=1, stderr="unexpected parse bug", stdout="")
        with mock.patch.dict(os.environ, {"CLI_FALLBACK": "limit"}), mock.patch("claude_cli.subprocess.run", return_value=bad):
            with self.assertRaises(RuntimeError):
                claude_cli.complete(None, "claude", MSGS, schema=SCHEMA)

    def test_roundrobin_alternates_both_subscriptions(self):
        ok_claude = NS(returncode=0, stderr="", stdout=json.dumps({"structured_output": {"ok": True}, "usage": {}}))
        ok_agy = NS(returncode=0, stderr="", stdout=json.dumps({"status": "SUCCESS", "structured_output": {"ok": True}, "usage": {}}))

        def fake_run(cmd, **_):
            return ok_agy if "agy" in Path(cmd[0]).name else ok_claude

        with mock.patch.dict(os.environ, {"LLM_CLI_ORDER": "roundrobin"}), mock.patch("claude_cli.subprocess.run", side_effect=fake_run):
            _, u1 = claude_cli.complete(None, "claude", MSGS, schema=SCHEMA)
            _, u2 = claude_cli.complete(None, "claude", MSGS, schema=SCHEMA)
        self.assertEqual({u1["provider"], u2["provider"]}, {"claude-code-cli", "agy-cli"})

    def test_kill_switch_blocks_cli_calls(self):
        with mock.patch.dict(os.environ, {"CLI_KILL_SWITCH": "1"}), mock.patch("claude_cli.subprocess.run") as run:
            with self.assertRaises(RuntimeError):
                claude_cli.complete(None, "claude", MSGS, schema=SCHEMA)
        self.assertEqual(run.call_count, 0)


if __name__ == "__main__":
    unittest.main()
