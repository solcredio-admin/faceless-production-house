import unittest
from analytics import derive, percentile, perf_score, classify, trend, _script_specificity
from learning import from_audience, add

CFG = {"min_sample": 10, "grow": {"min_trend": 1.2, "min_avg_view_pct": 50},
       "pause": {"max_trend": 0.8, "max_views_vs_portfolio": 0.25, "max_avg_view_pct": 35}}
W = {"views": 40, "avg_view_pct": 30, "engagement": 15, "subs_per_1k": 15}


class Metrics(unittest.TestCase):
    def test_derive(self):
        m = derive({"views": 2000, "likes": 80, "comments": 10, "shares": 10, "subscribersGained": 6, "averageViewPercentage": 71.5})
        self.assertEqual((m["engagement"], m["subs_per_1k"], m["avg_view_pct"]), (0.05, 3.0, 71.5))
        self.assertIsNone(derive({"views": 0})["engagement"])   # no division by zero, no invented number

    def test_percentile_and_score(self):
        self.assertEqual(percentile(5, [1, 5, 9]), 50.0)
        self.assertIsNone(percentile(None, [1, 2]))
        peers = [{"views": v, "avg_view_pct": p, "engagement": 0.02, "subs_per_1k": 1} for v, p in [(100, 40), (500, 60), (900, 80)]]
        self.assertGreater(perf_score(peers[2], peers, W), perf_score(peers[0], peers, W))


class Portfolio(unittest.TestCase):
    def test_needs_minimum_sample(self):
        self.assertEqual(classify({"n": 4, "median_views": 1e6, "trend": 3, "median_avg_view_pct": 90}, 100, CFG)[0], "INSUFFICIENT_DATA")

    def test_grow_optimize_pause(self):
        base = {"n": 12, "median_views": 1000, "median_avg_view_pct": 60}
        self.assertEqual(classify({**base, "trend": 1.5}, 1000, CFG)[0], "GROW")
        self.assertEqual(classify({**base, "trend": 1.0}, 1000, CFG)[0], "OPTIMIZE")
        self.assertEqual(classify({**base, "median_views": 100, "median_avg_view_pct": 20, "trend": 0.6}, 1000, CFG)[0], "PAUSE")

    def test_one_viral_video_is_not_success(self):
        views = [100] * 9 + [1_000_000]
        self.assertEqual(trend(views), 1.0)   # medians, not means: one outlier doesn't swing the trend

    def test_budget_pause(self):
        self.assertEqual(classify({"n": 0, "over_budget": True}, 0, CFG)[0], "PAUSE")


class AudienceLearning(unittest.TestCase):
    P = {"min_words": 110, "max_words": 180, "max_hook_words": 11, "min_specificity": 6.0}

    def test_moves_toward_top_third(self):
        top = [{"specificity": 10, "words": 120, "hook_words": 8}] * 3
        bottom = [{"specificity": 5, "words": 150, "hook_words": 14}] * 3
        p = from_audience(self.P, top, bottom)
        self.assertEqual((p["min_specificity"], p["max_words"], p["max_hook_words"]), (7.0, 175, 10))

    def test_too_little_data_changes_nothing(self):
        self.assertEqual(from_audience(self.P, [{"specificity": 9, "words": 1, "hook_words": 1}], []), self.P)

    def test_add(self):
        self.assertEqual(add({"a": (1, 0)}, {"a": (0.5, 0.5), "b": (0, 1)}), {"a": (1.5, 0.5), "b": (0, 1)})

    def test_script_specificity_fallback_for_structured_scripts(self):
        self.assertEqual(_script_specificity({"attempts": [{"specificity": 8.5}], "text": "hello"}), 8.5)
        # script_revision artifacts created before specificity logging still compute specificity from text
        val = _script_specificity({"attempts": [{"words": 10}], "text": "In 1977 NASA launched Voyager 1 toward Jupiter."})
        self.assertGreater(val, 0)


if __name__ == "__main__":
    unittest.main()
