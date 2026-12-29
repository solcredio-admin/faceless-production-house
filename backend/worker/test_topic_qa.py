import unittest
from topic_qa import check

RULES = {"min_demand_score": 20, "min_article_bytes": 8000,
         "sensitive": ["suicide", "terror", "massacre"], "not_advertiser_friendly": ["sex", "drug", "gambling"]}

def bd(demand=60, bytes_=20000, source="wikipedia", orig=90):
    return {"source": source, "components": {"demand": {"score": demand}, "originality": {"score": orig},
            "reliability": {"evidence": f"article length {bytes_:,} bytes"}}}

class TopicQA(unittest.TestCase):
    def test_good_topic_passes(self):
        self.assertEqual(check("Tacoma Narrows Bridge", bd(), 1, RULES)[:2], (True, "candidate"))

    def test_sensitive_is_rejected(self):
        ok, st, reasons, _ = check("The 1993 terrorist bombing", bd(), 1, RULES)
        self.assertEqual((ok, st), (False, "rejected")); self.assertIn("not_sensitive", reasons)

    def test_short_terms_need_whole_word(self):
        self.assertTrue(check("History of the sextant", bd(), 1, RULES)[0])
        self.assertFalse(check("Sex in ancient Rome", bd(), 1, RULES)[0])

    def test_explicit_headline_is_rejected(self):
        self.assertEqual(check("Google\u2019s Latest AI Model Let Me Strip My Selfie", bd(), 1, RULES)[:2], (False, "rejected"))

    def test_thin_material_goes_back_to_research(self):
        ok, st, reasons, _ = check("Obscure stub", bd(bytes_=2000), 1, RULES)
        self.assertEqual((ok, st), (False, "research")); self.assertEqual(reasons, ["enough_material"])

    def test_news_item_needs_two_sources(self):
        self.assertFalse(check("New probe launched", bd(source="rss"), 1, RULES)[0])
        self.assertTrue(check("New probe launched", bd(source="rss"), 2, RULES)[0])
        direct = {**bd(source="rss"), "direct_news": True,
                  "news_summary": "A leading AI tool shipped autonomous browser memory today, cutting workflow time in half while triggering new research on automation bias."}
        self.assertTrue(check("New AI memory feature", direct, 1, RULES)[0])

    def test_list_articles_are_not_explainable(self):
        ok, st, reasons, _ = check("List of building and structure collapses", bd(), 1, RULES)
        self.assertFalse(ok); self.assertIn("explainable", reasons)

    def test_low_demand_fails_audience(self):
        self.assertIn("clear_audience", check("Nobody searches this", bd(demand=5), 1, RULES)[2])

if __name__ == "__main__":
    unittest.main()
