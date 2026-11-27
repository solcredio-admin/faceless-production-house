import unittest
from research import norm, demand_score, trend_score, classify, total

class Scoring(unittest.TestCase):
    def test_norm_drops_stopwords_and_punctuation(self):
        self.assertEqual(norm("The Fall of the Tacoma Narrows Bridge!"), "fall tacoma narrows bridge")

    def test_demand_log_scale(self):
        self.assertEqual(demand_score(1_000), 0)
        self.assertAlmostEqual(demand_score(1_000_000), 100)
        self.assertAlmostEqual(demand_score(31_623), 50, places=0)

    def test_trend(self):
        self.assertAlmostEqual(trend_score([10] * 60), 50)
        self.assertAlmostEqual(trend_score([10] * 46 + [20] * 14), 100)
        self.assertAlmostEqual(trend_score([10] * 46 + [5] * 14), 0)
        self.assertEqual(trend_score([1, 2, 3]), 50)  # not enough data -> neutral

    def test_classify_matches_brief(self):
        th = {"priority": 85, "approved": 70, "research": 55}
        self.assertEqual([classify(s, th) for s in (90, 85, 70, 69.9, 55, 54)],
                         ["priority", "priority", "approved_candidate", "research_further", "research_further", "reject"])

    def test_total_is_weighted_mean(self):
        w = {"a": 20, "b": 80}
        self.assertEqual(total({"a": {"score": 100}, "b": {"score": 50}}, w), 60)

if __name__ == "__main__":
    unittest.main()
