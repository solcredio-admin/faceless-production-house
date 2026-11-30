import random
import unittest

from learning import arm_stats, choose, lessons, tighten, relax, blend, summarize_arms

TAGS = {"weak_hook": {"guidance": "Sharper hook."}, "too_generic": {"guidance": "Be specific."},
        "voice": {"guidance": None}, "boring_topic": {"guidance": None},
        "great_hook": {"positive": True, "guidance": "Keep concrete hooks."}}


class Lessons(unittest.TestCase):
    def test_most_frequent_tag_first_then_notes(self):
        rows = [("reject", ["too_generic"], "Felt like a Wikipedia summary"),
                ("revise", ["weak_hook", "too_generic"], None),
                ("reject", ["weak_hook", "voice"], "Hook was slow")]
        out = lessons(rows, TAGS)
        self.assertEqual(out[0], "Be specific.")  # tie on count -> first seen wins; both present
        self.assertIn("Sharper hook.", out)
        self.assertIn('Reviewer said: "Felt like a Wikipedia summary"', out)
        self.assertNotIn(None, out)

    def test_approvals_teach_what_to_keep(self):
        out = lessons([("approve", ["great_hook", "weak_hook"], "Great analogy")], TAGS)
        self.assertEqual(out, ["Keep concrete hooks.", 'Reviewer liked: "Great analogy" (keep doing this)'])


class Bandit(unittest.TestCase):
    def test_prefers_winning_arm_but_still_explores(self):
        rng = random.Random(7)
        stats = {"story": (9, 1), "explainer": (1, 9)}
        picks = [choose(["story", "explainer", "what_if"], stats, rng) for _ in range(2000)]
        self.assertGreater(picks.count("story"), picks.count("explainer") * 5)
        self.assertGreater(picks.count("what_if"), 100)  # untried arm keeps getting tested


class HonestSummary(unittest.TestCase):
    def test_no_leader_without_wins(self):
        s = summarize_arms({"question": (0, 2.5)}, ["question", "story", "imagine"])
        self.assertIsNone(s["leading"])
        self.assertEqual(s["avoiding"]["arm"], "question")
        self.assertEqual(s["untested"], ["story", "imagine"])

    def test_leader_needs_real_wins(self):
        s = summarize_arms({"story": (3, 1), "question": (0, 2)}, ["story", "question"])
        self.assertEqual((s["leading"]["arm"], s["avoiding"]["arm"]), ("story", "question"))


class CrossChannel(unittest.TestCase):
    def test_other_channels_count_half(self):
        self.assertEqual(blend({"question": (0, 1)}, {"question": (0, 2), "story": (2, 0)}),
                         {"question": (0, 2.0), "story": (1.0, 0.0)})

    def test_confident_bot_decisions_have_fractional_bandit_weight(self):
        class Rows:
            def __init__(self, rows): self.rows = rows
            def fetchall(self): return self.rows

        class Conn:
            def __init__(self):
                self.queries = []

            def execute(self, query, params):
                self.queries.append(query)
                if "FROM feedback" in query:
                    return Rows([(True, "story", 1, 0)])
                if "FROM bot_reviews" in query:
                    return Rows([(True, "story", 0.25, 0.25)])
                return Rows([])

        conn = Conn()
        self.assertEqual(arm_stats(conn, "CH01", "template")["story"], (1.25, 0.25))
        bot_query = next(query for query in conn.queries if "FROM bot_reviews" in query)
        self.assertIn("met.%%'", bot_query)


class QACalibration(unittest.TestCase):
    P = {"min_words": 110, "max_words": 180, "max_hook_words": 18, "min_specificity": 6.0}

    def test_tighten_follows_reasons(self):
        p = tighten(self.P, ["too_generic", "weak_hook", "too_long"])
        self.assertEqual((p["min_specificity"], p["max_hook_words"], p["max_words"]), (6.5, 17, 175))

    def test_bounds_hold(self):
        p = dict(self.P, min_specificity=15.0, max_hook_words=10)
        self.assertEqual(tighten(p, ["too_generic", "weak_hook"])["min_specificity"], 15.0)
        self.assertEqual(tighten(p, ["weak_hook"])["max_hook_words"], 10)

    def test_relax_only_when_check_fails_most_attempts(self):
        self.assertEqual(relax(self.P, {"specific": 0.5}), self.P)
        self.assertEqual(relax(self.P, {"specific": 0.8})["min_specificity"], 5.5)


if __name__ == "__main__":
    unittest.main()
