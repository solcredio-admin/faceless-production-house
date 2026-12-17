import os
import unittest
from contextlib import nullcontext
from unittest import mock

os.environ.setdefault("DATABASE_URL", "postgresql://test:test@127.0.0.1/test")
os.environ.setdefault("WORKER_TOKEN", "test-token")

import app


class Cursor:
    def __init__(self, rows=(), row=None):
        self.rows = rows
        self.row = row

    def fetchall(self):
        return self.rows

    def fetchone(self):
        return self.row

    def __iter__(self):
        return iter(self.rows)


class Connection:
    def __init__(self, portfolio_config=False):
        self.portfolio_config = portfolio_config
        self.reason_query = None

    def execute(self, query, _params=None):
        if "FROM channels ORDER BY id" in query:
            return Cursor([("CH01", "History", "active", None, {}, "narrator", 2, {})])
        if "FROM feedback f" in query:
            self.reason_query = query
            return Cursor([("CH01", "weak_hook", 1)])
        if "SELECT value FROM settings WHERE key='content'" in query:
            return Cursor(row=({"templates": ["template-a"], "hooks": ["hook-a"]},))
        if "SELECT strategy FROM channels" in query:
            return Cursor(row=({"personas": []},))
        if "key='nas_usage'" in query:
            return Cursor()
        if "sum(cost_usd)" in query:
            return Cursor(row=(0,))
        if query.startswith("SELECT count("):
            return Cursor(row=(0,))
        return Cursor()


class PortfolioEndpoint(unittest.TestCase):
    def test_feedback_reasons_use_lateral_unnest(self):
        first, second = Connection(), Connection(portfolio_config=True)
        with (
            mock.patch.object(app.pool, "connection", side_effect=[nullcontext(first), nullcontext(second)]),
            mock.patch("learning.arm_stats", return_value={}),
        ):
            result = app.portfolio_view()

        self.assertIn("CROSS JOIN LATERAL unnest(f.reasons)", first.reason_query)
        self.assertIn("GROUP BY f.channel_id, r.reason", first.reason_query)
        self.assertEqual(result["channels"][0]["reasons"], [["weak_hook", 1]])


if __name__ == "__main__":
    unittest.main()
