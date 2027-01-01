"""The subscriptions are the only writers: what llm.py does when they are used up, and the numbers behind /usage.
The bridge is the real one (scripts/cli_bridge.py) on a local port with a stand-in for the CLIs. The database part needs postgresql@17."""
import http.server, json, os, shutil, socket, subprocess, sys, tempfile, threading, unittest, urllib.error
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

os.environ.setdefault("DATABASE_URL", "postgresql://localhost/fphouse")
os.environ.setdefault("WORKER_TOKEN", "test-token")
sys.path[:0] = [str(Path(__file__).resolve().parent), str(Path(__file__).resolve().parents[2] / "scripts")]

import app, budget, cli_bridge, llm, packaging, style_from_reference

PG_BIN = Path(os.environ.get("PG_BIN", "/opt/homebrew/opt/postgresql@17/bin"))
REPO = Path(__file__).resolve().parents[2]
ASK = [{"role": "user", "content": "hi"}]
LANES = {"checked_at": "2026-12-31T00:00:00+00:00", "open": True, "retry_at": None, "lanes": []}


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class Settings:
    """Stands in for the database; the local model is still in settings.llm, to prove that nobody calls it."""
    def __init__(self, subs="true"):
        self.subs, self.logged = subs, []

    def execute(self, sql, params=()):
        if "INSERT INTO ai_usage" in sql:
            self.logged.append(params)
        row = (self.subs,) if "cli_subs" in sql else ({"base_url": "http://llm:8080/v1", "model": "qwen3-4b"},)
        return mock.Mock(fetchone=lambda: row)

    def commit(self):
        pass


class Bridge(unittest.TestCase):
    def setUp(self):
        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), cli_bridge.Handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        self.cli = mock.Mock(return_value=("ok", {"provider": "agy-cli", "model": "gemini", "input_tokens": 7, "output_tokens": 3}))
        for p in (mock.patch.dict(os.environ, {"CLI_BRIDGE_URL": f"http://127.0.0.1:{server.server_port}", "CLI_BRIDGE_TOKEN": "t"}),
                  mock.patch.object(cli_bridge.claude_cli, "complete", self.cli), mock.patch.object(cli_bridge.claude_cli, "usage", lambda: LANES),
                  mock.patch.object(llm, "_openai", side_effect=AssertionError("the local model was asked"))):
            p.start()
            self.addCleanup(p.stop)

    def assert_waits(self, minutes, conn=None):
        with self.assertRaises(llm.BudgetWait) as e:
            llm.complete(conn or Settings(), "writer", ASK, task="script")
        self.assertAlmostEqual((e.exception.retry_at - datetime.now(timezone.utc)).total_seconds(), minutes * 60, delta=5)

    def test_every_task_goes_through_the_bridge_and_is_logged(self):
        c = Settings()
        for task, tier in (("titles", "light"), ("hooks", "light"), ("visual_queries", "light"), ("style_draft", "light"), ("script", "full"),
                           ("quality_review", "full"), ("packaging", "full"), ("scene_design", "full"), (None, "full")):
            text, used = llm.complete(c, "writer", ASK, task=task)
            self.assertEqual((text, used["provider"], self.cli.call_args.kwargs["tier"]), ("ok", "agy-cli", tier), task)
        self.assertEqual(len(c.logged), 9)
        self.assertEqual(c.logged[0][1:6], ("agy-cli", "gemini", "titles", 7, 3))

    def test_used_up_waits_until_the_bridge_says(self):
        self.cli.side_effect = cli_bridge.claude_cli.BudgetExhausted((datetime.now() + timedelta(hours=3)).timestamp())
        self.assert_waits(180)

    def test_a_broken_missing_or_switched_off_bridge_waits_ten_minutes(self):
        self.cli.side_effect = RuntimeError("both CLIs crashed")
        self.assert_waits(10)
        self.cli.reset_mock()
        self.assert_waits(10, Settings(subs="false"))
        self.cli.assert_not_called()
        with mock.patch.dict(os.environ, {"CLI_BRIDGE_URL": f"http://127.0.0.1:{free_port()}"}):
            self.assert_waits(10)

    def test_callers_let_it_through(self):
        self.cli.side_effect = cli_bridge.claude_cli.BudgetExhausted(2e9)
        with mock.patch.object(packaging, "pick_three", return_value=list(packaging.ARCHETYPES)[:3]), \
             mock.patch.object(packaging, "archetype_stats"), self.assertRaises(llm.BudgetWait):
            packaging.packages(Settings(), "P-1", "CH01", "A script.")
        with mock.patch.object(style_from_reference, "style_json", return_value={}), self.assertRaises(llm.BudgetWait):
            style_from_reference.draft_style("ref", {}, "", llm_fn=lambda *_: llm.complete(Settings(), "writer", ASK, task="style_draft"))

    def test_usage_needs_the_token(self):
        self.assertEqual(budget.bridge(), {"bridge": LANES})
        with mock.patch.object(cli_bridge, "_token", lambda: "other"), self.assertRaises(urllib.error.HTTPError):
            llm.bridge_call("/usage")
        with mock.patch.dict(os.environ, {"CLI_BRIDGE_URL": f"http://127.0.0.1:{free_port()}"}):
            self.assertIsNone(budget.bridge()["bridge"])
            self.assertTrue(budget.bridge()["error"])


class WithoutBridge(unittest.TestCase):
    def test_a_direct_provider_still_works(self):
        with mock.patch.dict(os.environ, {"CLI_BRIDGE_URL": ""}), mock.patch.object(llm, "_openai", return_value=("ok", 1, 1, "http://x/v1")):
            self.assertEqual(llm.complete(Settings(), "writer", ASK)[0], "ok")


@unittest.skipUnless((PG_BIN / "initdb").is_file(), "needs postgresql@17")
class Numbers(unittest.TestCase):
    def setUp(self):
        tmp = Path(tempfile.mkdtemp(prefix="fph-budget-"))
        self.addCleanup(shutil.rmtree, tmp, True)
        port, env = free_port(), {**os.environ, "LC_ALL": "en_US.UTF-8"}
        subprocess.run([PG_BIN / "initdb", "-D", tmp / "pg", "-U", "fph", "--auth=trust", "-E", "UTF8"], env=env, check=True, capture_output=True)
        subprocess.run([PG_BIN / "pg_ctl", "-D", tmp / "pg", "-l", tmp / "pg.log", "-w", "-o", f"-p {port} -h 127.0.0.1 -k ''", "start"],
                       env=env, check=True, capture_output=True)
        self.addCleanup(subprocess.run, [PG_BIN / "pg_ctl", "-D", tmp / "pg", "-m", "immediate", "stop"], capture_output=True)
        self.pool = app.ConnectionPool(f"postgresql://fph@127.0.0.1:{port}/postgres", min_size=1, max_size=2, open=True)
        self.addCleanup(self.pool.close)
        with mock.patch.object(app, "pool", self.pool), mock.patch.object(app, "MIGRATIONS", REPO / "database/migrations"):
            app.migrate()

    def test_sums_pause_and_migration(self):
        with self.pool.connection() as c:
            read = lambda: c.execute("SELECT value FROM settings WHERE key='llm'").fetchone()[0]
            roles = read()
            self.assertEqual((roles["writer"]["provider"], roles["writer"]["timeout_s"], roles["claude"]["provider"]), ("cli_bridge", 600, "anthropic"))
            self.assertNotIn("http://llm", str(roles))
            c.execute((REPO / "database/migrations/0042_cli_only.sql").read_text())   # again: nothing changes
            self.assertEqual(read(), roles)

            self.assertEqual(budget.tokens(c), {"tokens": {"last_5h": [], "today": [], "last_7d": []}, "daily": [], "by_task": [], "per_video": None})
            for i, status in enumerate(("published", "scheduled", "scripting")):
                tid = c.execute("INSERT INTO topics (channel_id, title, normalized) VALUES ('CH01', %s, %s) RETURNING id", (status, status)).fetchone()[0]
                c.execute("INSERT INTO productions (id, channel_id, topic_id, format, template, storage_path, status) "
                          "VALUES (%s, 'CH01', %s, 'short', 'explainer', '/tmp/p', %s)", (f"P-{i}", tid, status))
            add = lambda pid, provider, task, tokens, ago: c.execute(
                "INSERT INTO ai_usage (production_id, provider, model, task, input_tokens, output_tokens, at) VALUES (%s,%s,'m',%s,%s,10,now() - %s::interval)",
                (pid, provider, task, tokens, ago))
            add("P-0", "agy-cli", "script", 90, "1 minute")
            add("P-0", "agy-cli", "titles", 190, "2 days")
            add("P-1", "http://llm:8080/v1", "script", 90, "2 days")
            add("P-2", "agy-cli", "script", 9990, "8 days")
            got = budget.tokens(c)
            self.assertEqual(got["tokens"]["last_5h"], [{"provider": "agy-cli", "calls": 1, "input_tokens": 90, "output_tokens": 10}])
            self.assertEqual([(r["provider"], r["calls"]) for r in got["tokens"]["last_7d"]], [("agy-cli", 2), ("local", 1)])
            self.assertEqual([(r["provider"], r["tokens"]) for r in got["daily"]], [("agy-cli", 200), ("local", 100), ("agy-cli", 100)])
            self.assertEqual(got["by_task"], [{"task": "script", "tokens": 200, "calls": 2}, {"task": "titles", "tokens": 200, "calls": 1}])
            self.assertEqual(got["per_video"], 200)

            self.assertIsNone(budget.paused_until(c))
            later = datetime.now(timezone.utc) + timedelta(hours=1)
            budget.pause(c, later, "5h limit")
            self.assertEqual(budget.paused_until(c), later)
            budget.pause(c, later - timedelta(hours=2), "5h limit")
            self.assertIsNone(budget.paused_until(c))

        api = app.FastAPI()
        api.include_router(budget.router(self.pool, app.auth))
        from fastapi.testclient import TestClient
        client = TestClient(api)
        self.assertIn(client.get("/usage").status_code, (401, 403))
        with mock.patch.object(budget, "bridge", lambda: {"bridge": LANES}):
            body = client.get("/usage", headers={"Authorization": f"Bearer {app.TOKEN}"}).json()
        self.assertEqual(sorted(body), ["bridge", "by_task", "daily", "per_video", "render", "tokens"])

    def test_grow_categories(self):
        import research
        reply = json.dumps({"categories": ["Volcanoes of Iceland", "Category:Supervolcanoes", "Tiny stub category", "Volcanoes"]})
        sizes = {"Volcanoes of Iceland": (["a"] * 30, []), "Supervolcanoes": (["b"] * 5, ["x", "y"]), "Tiny stub category": (["c"], [])}
        with self.pool.connection() as c:
            c.execute("UPDATE channels SET strategy = strategy || '{\"wikipedia_categories\": [\"Volcanoes\"]}' WHERE id='CH03'")
        with mock.patch.dict(os.environ, {"DATABASE_URL": self.pool.conninfo}), \
             mock.patch.object(llm, "complete", return_value=(reply, {})) as ask, \
             mock.patch.object(research, "_members", side_effect=lambda c, cat: sizes[cat]):
            self.assertEqual(research.grow_categories("CH03"), ["Volcanoes of Iceland", "Supervolcanoes"])
            self.assertEqual(research.grow_categories("CH03"), "grown recently")   # once per 12 hours
            self.assertEqual(ask.call_count, 1)
            self.assertEqual(ask.call_args.kwargs["task"], "category_ideas")
        with self.pool.connection() as c:
            self.assertEqual(c.execute("SELECT strategy->'wikipedia_categories' FROM channels WHERE id='CH03'").fetchone()[0],
                             ["Volcanoes", "Volcanoes of Iceland", "Supervolcanoes"])

    def test_topic_fit_check(self):
        import topic_qa
        bd = {"source": "wikipedia", "class": "approved_candidate", "components": {"demand": {"score": 90}, "reliability": {"evidence": "20,000 bytes"}}}
        with self.pool.connection() as c:
            c.execute("UPDATE channels SET strategy = strategy || '{\"fit_check\": true}', description='Filipino love life' WHERE id='CH02'")
            ids = [c.execute("INSERT INTO topics (channel_id, title, normalized, score, score_breakdown) VALUES (%s, %s, %s, 80, %s) RETURNING id",
                             (ch, t, t, json.dumps(bd))).fetchone()[0] for ch, t in (("CH02", "Ghosting"), ("CH02", "Baba Yaga"), ("CH01", "Robotics"))]
        status = lambda: {r[0]: (r[1], r[2]) for r in self.pool.connection().__enter__().execute(
            "SELECT id, status, qa->'checks'->>'fits_channel' FROM topics WHERE id = ANY(%s)", (ids,)).fetchall()}
        with mock.patch.dict(os.environ, {"DATABASE_URL": self.pool.conninfo}), \
             mock.patch.object(topic_qa, "fits", side_effect=llm.BudgetWait("used up")):
            with self.assertRaises(llm.BudgetWait):
                topic_qa.run({})
        with self.pool.connection() as c:
            self.assertEqual(c.execute("SELECT count(*) FROM topics WHERE id = ANY(%s) AND qa IS NULL", (ids[:2],)).fetchone()[0], 2)
            self.assertIsNotNone(c.execute("SELECT qa FROM topics WHERE id=%s", (ids[2],)).fetchone()[0])   # other channels go on
        with mock.patch.dict(os.environ, {"DATABASE_URL": self.pool.conninfo}), \
             mock.patch.object(topic_qa, "fits", return_value={ids[0]}) as asked:
            out = topic_qa.run({})
        self.assertEqual([t for _, t in asked.call_args[0][2]], ["Ghosting", "Baba Yaga"])
        self.assertEqual((out["passed"], out["off_niche"]), (1, 1))
        got = status()
        self.assertEqual((got[ids[0]], got[ids[1]]), (("candidate", "true"), ("archived", "false")))
        self.assertIn("Filipino love life", topic_qa.fit_prompt({"name": "X", "description": "Filipino love life", "strategy": {}}, [(1, "a")])[1]["content"])

    def test_render_turns_and_backlog(self):
        with self.pool.connection() as c:
            for i, ch in enumerate(("CH06", "CH06", "CH06", "CH01", "CH04")):
                tid = c.execute("INSERT INTO topics (channel_id, title, normalized) VALUES (%s, %s, %s) RETURNING id", (ch, f"t{i}", f"t{i}")).fetchone()[0]
                c.execute("INSERT INTO productions (id, channel_id, topic_id, format, template, storage_path, status) "
                          "VALUES (%s, %s, %s, 'short', 'explainer', '/tmp/p', 'rendering')", (f"P-{i}", ch, tid))
            c.execute("INSERT INTO jobs (kind, payload, status, started_at) VALUES ('render', '{\"production_id\": \"P-0\"}', 'done', now() - interval '1 hour'), "
                      "('render', '{\"production_id\": \"P-4\"}', 'done', now() - interval '3 hours')")
            for pid in ("P-1", "P-2", "P-3", "P-4"):   # queued oldest first: two CH06 ahead of CH01
                c.execute("INSERT INTO jobs (kind, payload, priority) VALUES ('render', %s, 40)", (json.dumps({"production_id": pid}),))
            backlog_ok = lambda: c.execute(f"SELECT {app.RENDER_BACKLOG_OK} FROM settings s WHERE s.key='content'").fetchone()[0]
            self.assertFalse(backlog_ok())
            for ch in ("CH02", "CH06"):   # a ready topic each; CH06 has videos in the works, CH02 none
                c.execute("UPDATE channels SET status='active' WHERE id=%s", (ch,))
                c.execute("INSERT INTO topics (channel_id, title, normalized, status, score, qa) VALUES (%s, 'ready', 'ready', 'candidate', 99, '{\"passed\": true}')", (ch,))
            start = next(q for k, q in app.STAGES if k == "start_production")
            self.assertEqual([r[0]["channel_id"] for r in c.execute(start).fetchall()], ["CH02"])
            c.execute("UPDATE channels SET strategy = strategy || '{\"require_topic_approval\": true}' WHERE id='CH02'")
            self.assertEqual(c.execute(start).fetchall(), [])              # approved topics only: a scored one is not enough
            c.execute("UPDATE topics SET status='approved' WHERE channel_id='CH02'")
            self.assertEqual([r[0]["channel_id"] for r in c.execute(start).fetchall()], ["CH02"])
            import production
            c.execute("UPDATE productions SET status='rejected' WHERE id='P-0'")
            production.set_status(c, "P-0", "assets")                      # a stage still running when it was rejected
            self.assertEqual(c.execute("SELECT status FROM productions WHERE id='P-0'").fetchone()[0], "rejected")
            production.set_status(c, "P-0", "video_qa", reopen=True)       # a person's revert
            self.assertEqual(c.execute("SELECT status FROM productions WHERE id='P-0'").fetchone()[0], "video_qa")
        with mock.patch.object(app, "pool", self.pool):
            order = [app.claim("blender", "render")["payload"]["production_id"] for _ in range(4)]
        # CH01 never rendered, CH04 rendered 3 h ago, CH06 1 h ago; once claimed a channel's turn moves to the back
        self.assertEqual(order, ["P-3", "P-4", "P-1", "P-2"])
        with self.pool.connection() as c:
            self.assertTrue(backlog_ok())
            self.assertEqual(sum(app.RENDER_BACKLOG_OK in q for k, q in app.STAGES if k == "start_production"), 2)


if __name__ == "__main__":
    unittest.main()
