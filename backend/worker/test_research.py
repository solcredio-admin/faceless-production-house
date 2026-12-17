import unittest
from research import norm, demand_score, trend_score, classify, total, mapping_ok, min_views_for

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

class AudienceFloor(unittest.TestCase):
    def test_min_views_is_inverse_of_demand_score(self):
        self.assertEqual(min_views_for(20), 3981)
        self.assertAlmostEqual(demand_score(min_views_for(20)), 20, places=0)


class Mapping(unittest.TestCase):
    def test_real_matches(self):
        self.assertTrue(mapping_ok("NASA's Voyager 1 is now so far away that light takes 24 hours", "Voyager 1"))
        self.assertTrue(mapping_ok("What really happened at FTX", "FTX"))

    def test_wrong_matches_from_this_run(self):
        self.assertFalse(mapping_ok("Earth's core may be leaking a 4.5-billion-year-old secret", "Reddit"))
        self.assertFalse(mapping_ok("Our 2027 Innovators Under 35 competition is now open", "United Football League (2024–present)"))
        self.assertFalse(mapping_ok("How much more air can come out of the AI trade?", "AI build-out financing"))
        self.assertFalse(mapping_ok("Man hired by Russia spied on Silicon Valley tech", "Peter Thiel"))


if __name__ == "__main__":
    unittest.main()


class Competition(unittest.TestCase):
    def test_score_falls_as_the_field_gets_bigger_and_stays_neutral_without_a_key(self):
        from unittest import mock
        import research
        self.assertEqual(research.competition_score([]), 90.0)
        self.assertEqual(research.competition_score([100]), 99.9)
        self.assertGreater(research.competition_score([5_000]), research.competition_score([2_000_000]))
        with mock.patch.dict("os.environ", {}, clear=True), mock.patch.object(research, "youtube_auth", return_value=None):
            self.assertEqual(research.competition(None, "x")["score"], 50.0)

    def test_a_trending_video_becomes_its_wikipedia_subject(self):
        from unittest import mock
        import research
        saved = []

        class Db:
            def execute(self, sql, args=None):
                if sql.startswith("INSERT INTO topics"):
                    saved.append((args[1], args[5].obj))
                if sql.startswith("INSERT INTO sources"):
                    saved.append(args[0])
                return mock.Mock(fetchone=lambda: (0,))

            def commit(self):
                pass
        cfg = {"duplicate_similarity": 0.6, "weights": {"demand": 1}, "thresholds": {"priority": 80, "approved": 65, "research": 40}}
        stats = {"inserted": 0, "no_data": 0, "excluded": 0, "duplicates": 0, "by_class": {}}
        cand = ("The Roman Empire EXPLAINED!!", "youtube", None, "https://youtu.be/abc", None)
        with mock.patch.object(research, "search_article", return_value="Roman Empire"), \
             mock.patch.object(research, "competition", return_value={"score": 50.0}):
            research._score_one(Db(), cand, "CH01", {}, cfg, [], {"Roman Empire": 90000}, stats, {"Roman Empire": [900] * 60})
        title, breakdown = saved[0]
        self.assertEqual((title, breakdown["trending_video"]), ("Roman Empire", "https://youtu.be/abc"))
        self.assertEqual(saved[1:], ["https://en.wikipedia.org/wiki/Roman_Empire"])   # the video is not a fact source

    def test_trending_titles_are_unescaped_and_linked(self):
        from datetime import date
        from unittest import mock
        import research
        hit = {"id": {"videoId": "abc"}, "snippet": {"title": "Rome&#39;s fall", "publishedAt": "2026-12-01T00:00:00Z"}}
        with mock.patch.object(research, "youtube_get", return_value={"items": [hit]}):
            self.assertEqual(research.youtube_trending("history", {}),
                             [("Rome's fall", "https://www.youtube.com/watch?v=abc", date(2026, 12, 1))])

    def test_clean_query_strips_clickbait_and_popular_reads_chart(self):
        from datetime import date
        from unittest import mock
        import research
        self.assertEqual(research.clean_query("Why the Voyager 1 Probe Changed Everything! (Explained) #shorts"),
                         "the Voyager 1 Probe")
        self.assertEqual(research.clean_query("The Antikythera Mechanism [4K] | Ancient Tech"),
                         "The Antikythera Mechanism")
        hit = {"id": "xyz", "snippet": {"title": "James Webb&#39;s New Discovery", "publishedAt": "2026-12-10T00:00:00Z"}}
        with mock.patch.object(research, "youtube_get", return_value={"items": [hit]}):
            self.assertEqual(research.youtube_popular("28", {}),
                             [("James Webb's New Discovery", "https://www.youtube.com/watch?v=xyz", date(2026, 12, 10))])

    def test_direct_news_channel_scores_fresh_ai_rss_without_wikipedia(self):
        from datetime import date
        from unittest import mock
        import research
        saved = []

        class Db:
            def execute(self, sql, args=None):
                if sql.startswith("INSERT INTO topics"):
                    saved.append((args[1], args[4], args[5].obj))
                return mock.Mock(fetchone=lambda: (0,))

            def commit(self):
                pass

        cfg = {"duplicate_similarity": 0.6, "weights": {"demand": 20, "trend": 15, "reliability": 5},
               "thresholds": {"priority": 85, "approved": 70, "research": 55}, "trending_bonus": 8}
        stats = {"inserted": 0, "no_data": 0, "excluded": 0, "duplicates": 0, "by_class": {}}
        cand = ("New AI Agent Memory Feature Changes How People Trust Assistants", "rss", None,
                "https://www.technologyreview.com/2026/12/17/ai-agent-memory", date.today(),
                "A leading AI assistant now remembers every work session across tools, boosting productivity by 40% while raising psychology questions about human over-reliance.")
        with mock.patch.object(research, "lookup_article", return_value=None), \
             mock.patch.object(research, "competition", return_value={"score": 60.0}):
            research._score_one(Db(), cand, "CH06", {"direct_news": True}, cfg, [], {}, stats)
        self.assertEqual(stats["inserted"], 1)
        title, score, bd = saved[0]
        self.assertTrue(bd["direct_news"])
        self.assertIn("40%", bd["news_summary"])
        self.assertGreaterEqual(score, 70)
