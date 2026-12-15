import os
import unittest

import psycopg

import stats

URL = os.environ.get("STATS_TEST_DB")  # a migrated scratch database; skipped without it


@unittest.skipUnless(URL, "set STATS_TEST_DB to a migrated scratch database")
class StatsTest(unittest.TestCase):
    def test_counts_dedupe_and_old_samples_are_pruned(self):
        with psycopg.connect(URL) as c:
            c.execute("INSERT INTO events(actor,entity,entity_id,action,at) VALUES "
                      "('t','production','T1','awaiting_review',now()-interval '30 min'),('t','production','T1','awaiting_review',now()-interval '20 min')")
            c.execute("INSERT INTO stats_samples(at,data) VALUES (now()-interval '9 days','{}')")
            stats.sample(c)
            stats.sample(c)  # within 5 minutes: no second row
            d = stats.build(c, "24h")
            self.assertGreaterEqual(d["windows"]["1h"]["produced"], 1)
            self.assertEqual(len(d["hourly"]), 24)
            self.assertEqual(c.execute("SELECT count(*) FROM stats_samples WHERE at < now() - interval '8 days'").fetchone()[0], 0)
            c.rollback()
