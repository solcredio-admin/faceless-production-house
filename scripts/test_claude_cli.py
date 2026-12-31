import json, os, sys, tempfile, time, unittest
from pathlib import Path
from types import SimpleNamespace as NS
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import claude_cli

MSGS = [{"role": "system", "content": "Be brief."}, {"role": "user", "content": "Say ok."}]
SCHEMA = {"type": "object", "required": ["ok"], "properties": {"ok": {"type": "boolean"}}}
DAY, WEEK = 86400, 7 * 86400
LIMIT = NS(returncode=1, stderr="You've hit your usage limit. Try again later.", stdout="")
BROKEN = NS(returncode=1, stderr="unexpected parse bug", stdout="")


def iso(t):
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(t))


def bucket(kind, window, used, resets_at=None):
    return {"id": f"{kind}-{window}", "window": window, "remaining_fraction": 1 - used, **({"reset_time": iso(resets_at)} if resets_at else {})}


class Lanes(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.now = int(time.time())
        self.agy = []          # buckets of `agy usage`; None = the command fails
        self.answers = {}      # model or CLI name -> the reply instead of a good one
        self.calls = []        # models asked, in order
        self.usage_reads = 0
        self.event = None      # rate_limit_info the claude CLI reports
        env = {k: v for k, v in os.environ.items() if not k.startswith(("LLM_CLI", "CLAUDE", "AGY", "CLI_"))}
        for p in (mock.patch.dict(os.environ, env, clear=True), mock.patch("claude_cli.subprocess.run", side_effect=self.run_cli),
                  mock.patch.object(claude_cli, "CLAUDE_USAGE_FILE", Path(tmp.name) / "claude_usage.json"),
                  mock.patch.object(claude_cli, "_cooldown_until", {}), mock.patch.object(claude_cli, "_agy_usage", {"at": 0.0, "lanes": {}}),
                  mock.patch.object(claude_cli, "_rr", iter(["agy", "claude"] * 5))):
            p.start()
            self.addCleanup(p.stop)

    def run_cli(self, cmd, **_):
        cli = Path(cmd[0]).name
        if cmd[1] == "usage":
            self.usage_reads += 1
            if self.agy is None:
                raise FileNotFoundError("agy")
            return NS(returncode=0, stderr="", stdout=json.dumps({"command": {"name": "usage", "data": {"groups": [{"buckets": self.agy}]}}}))
        model = cmd[cmd.index("--model") + 1] if "--model" in cmd else cli   # no --model: the CLI's own default
        self.calls.append(model)
        if bad := self.answers.get(model) or self.answers.get(cli):
            return bad
        reply = {"structured_output": {"ok": True}, "usage": {"input_tokens": 10, "output_tokens": 5}}
        if cli == "agy":
            return NS(returncode=0, stderr="", stdout=json.dumps({"status": "SUCCESS", **reply}))
        lines = [{"type": "system"}, *([{"type": "rate_limit_event", "rate_limit_info": self.event}] if self.event else []), {"type": "result", **reply}]
        return NS(returncode=0, stderr="", stdout="\n".join(map(json.dumps, lines)))

    def ask(self, **kw):
        text, used = claude_cli.complete(None, "cli", MSGS, schema=SCHEMA, **kw)
        self.assertEqual(json.loads(text), {"ok": True})
        self.assertEqual(used["model"], "default" if self.calls[-1] in ("agy", "claude") else self.calls[-1])
        return self.calls[-1]

    def claude_used(self, five=0.0, week=0.0, week_reset=None):
        claude_cli._keep_claude_usage([{"rate_limit_info": {"status": "allowed", "unifiedWindows": {
            "five_hour": {"utilization": five, "resetsAt": self.now + 3600},
            "seven_day": {"utilization": week, "resetsAt": week_reset or self.now + DAY}}}}])

    # ---------- order and models ----------

    def test_agy_first_and_usage_is_cached(self):
        self.assertEqual([self.ask(), self.ask()], ["agy"] * 2)
        self.assertEqual(self.usage_reads, 1)

    def test_a_broken_lane_fails_over_in_order(self):
        self.answers = {"agy": BROKEN}
        self.assertEqual(self.ask(), "claude")
        self.assertEqual(self.calls, ["agy", "claude"])

    def test_a_model_is_only_named_when_the_owner_set_one(self):
        self.answers = {"agy": BROKEN}
        self.assertEqual(self.ask(tier="light"), "claude")
        self.assertEqual(self.calls, ["agy", "claude"])
        with mock.patch.dict(os.environ, {"CLAUDE_MODEL_LIGHT": "mine"}):
            self.assertEqual(self.ask(tier="light"), "mine")

    def test_order_env_is_respected(self):
        with mock.patch.dict(os.environ, {"LLM_CLI_ORDER": "claude,agy"}):
            self.assertEqual(self.ask(), "claude")
        with mock.patch.dict(os.environ, {"LLM_CLI_ORDER": "roundrobin"}):
            self.assertEqual([self.ask(), self.ask()], ["agy", "claude"])

    # ---------- limits ----------

    def test_full_5h_window_closes_only_its_lane(self):
        self.agy = [bucket("gemini", "5h", 0.97, self.now + 3600)]
        self.assertEqual(self.ask(), "claude")
        lane = claude_cli.usage()["lanes"][0]
        self.assertEqual((lane["open"], lane["why"], lane["windows"]["5h"]["used"]), (False, "5h limit", 0.97))

    def test_weekly_pace_closes_a_lane_until_the_line_catches_up(self):
        reset = self.now + 5 * DAY    # two of seven days gone: 28.6 % + 10 % may be used
        self.agy = [bucket("gemini", "weekly", 0.38, reset)]
        self.assertEqual(self.ask(), "agy")
        self.agy = [bucket("gemini", "weekly", 0.39, reset)]
        claude_cli._agy_usage["at"] = 0
        self.assertEqual(self.ask(), "claude")
        lane = claude_cli.usage()["lanes"][0]
        self.assertEqual(lane["why"], "weekly pace")
        self.assertAlmostEqual(lane["windows"]["weekly"]["pace"], 0.3857, places=3)

    def test_weekly_resets_are_known_without_a_reading(self):
        manila = lambda t: time.strftime("%a %H:%M", time.gmtime(t + 8 * 3600))
        for lane, when in (("agy-gemini", "Thu 07:30"), ("claude", "Fri 10:00")):
            state = claude_cli._lane_state(lane, {}, self.now)
            self.assertEqual((state["open"], manila(state["windows"]["weekly"]["resets_at"])), (True, when))
            self.assertTrue(0 < state["windows"]["weekly"]["resets_at"] - self.now <= WEEK)

    def test_nearly_empty_week_stays_closed_until_its_reset(self):
        state = claude_cli._lane_state("claude", {"weekly": {"used": 0.985, "resets_at": self.now + 60}}, self.now)
        self.assertEqual((state["open"], state["opens_at"]), (False, self.now + 60))

    def test_all_closed_says_when_the_first_lane_opens(self):
        self.agy = [bucket("gemini", "5h", 1, self.now + 7200)]
        self.claude_used(five=0.99)                                       # back in an hour
        with self.assertRaises(claude_cli.BudgetExhausted) as e:
            self.ask()
        self.assertEqual(e.exception.retry_at.timestamp(), self.now + 3600)
        self.assertEqual(self.calls, [])
        shown = claude_cli.usage()
        self.assertEqual((shown["open"], shown["retry_at"][:19]), (False, iso(self.now + 3600)[:19]))
        self.claude_used(week=1.0)
        self.agy[0] = bucket("gemini", "weekly", 0.5, self.now + 5 * DAY)   # the line reaches 50 % at 0.4 of the week
        claude_cli._agy_usage["at"] = 0
        with self.assertRaises(claude_cli.BudgetExhausted) as e:
            self.ask()
        pace_reached = self.now + 5 * DAY - WEEK + 0.4 * WEEK
        self.assertAlmostEqual(e.exception.retry_at.timestamp(), pace_reached, delta=61)
        lanes = {"weekly": {"used": 0.5, "resets_at": self.now + 5 * DAY}}
        self.assertTrue(claude_cli._lane_state("agy-gemini", lanes, e.exception.retry_at.timestamp())["open"])

    def test_limit_errors_cool_down_every_lane_then_wait(self):
        self.answers = {"agy": LIMIT, "claude": LIMIT}
        with self.assertRaises(claude_cli.BudgetExhausted) as e:
            self.ask()
        self.assertAlmostEqual(e.exception.retry_at.timestamp(), time.time() + 900, delta=5)
        self.assertEqual(len(self.calls), 2)
        with self.assertRaises(claude_cli.BudgetExhausted):
            self.ask()
        self.assertEqual(len(self.calls), 2)      # nobody is asked during the cooldown

    def test_a_crash_is_not_a_limit(self):
        event = json.dumps({"type": "rate_limit_event", "rate_limit_info": {"status": "allowed"}})
        self.answers = {"agy": BROKEN, "claude": NS(returncode=1, stderr="", stdout=event)}
        with self.assertRaises(RuntimeError) as e:
            self.ask()
        self.assertNotIsInstance(e.exception, claude_cli.BudgetExhausted)
        self.assertEqual(claude_cli._cooldown_until, {})

    def test_unknown_usage_counts_as_open(self):
        self.agy = None
        self.assertEqual(self.ask(), "agy")
        self.assertTrue(all(x["open"] for x in claude_cli.usage()["lanes"]))

    # ---------- Claude's own reading ----------

    def test_claudes_reading_is_on_disk_and_ends_at_its_reset(self):
        self.event = {"status": "allowed", "rateLimitType": "five_hour", "resetsAt": self.now + 3600, "unifiedWindows": {
            "five_hour": {"utilization": 0.98, "resetsAt": self.now + 3600}, "seven_day": {"utilization": 0.42, "resetsAt": self.now + DAY}}}
        with mock.patch.dict(os.environ, {"LLM_CLI_ORDER": "claude"}):
            self.ask()
            # nothing is held in memory, so this is also what a restarted bridge sees
            self.assertEqual(json.loads(claude_cli.CLAUDE_USAGE_FILE.read_text())["weekly"]["used"], 0.42)
            with self.assertRaises(claude_cli.BudgetExhausted):
                self.ask()
            with mock.patch("claude_cli.time.time", return_value=self.now + 3601):
                self.assertEqual(self.ask(), "claude")

    def test_a_rejected_event_closes_the_window_it_names(self):
        claude_cli._keep_claude_usage([{"rate_limit_info": {"status": "rejected", "rateLimitType": "seven_day", "resetsAt": self.now + DAY}}])
        lane = claude_cli.usage()["lanes"][1]
        self.assertEqual((lane["id"], lane["open"], lane["windows"]["weekly"]["used"]), ("claude", False, 1.0))

    # ---------- switches ----------

    def test_limit_only_mode_does_not_failover_on_non_limit_error(self):
        self.answers = {"agy": BROKEN}
        with mock.patch.dict(os.environ, {"CLI_FALLBACK": "limit"}), self.assertRaises(RuntimeError):
            self.ask()
        self.assertEqual(len(self.calls), 1)

    def test_kill_switch_blocks_cli_calls(self):
        with mock.patch.dict(os.environ, {"CLI_KILL_SWITCH": "1"}):
            with self.assertRaises(RuntimeError):
                self.ask()
            self.assertFalse(claude_cli.usage()["open"])
        self.assertEqual(self.calls, [])


if __name__ == "__main__":
    unittest.main()
