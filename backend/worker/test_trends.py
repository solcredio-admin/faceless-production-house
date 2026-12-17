"""Unit tests for Phase 9: Trending Formula Engine (trends.py, formulas.py, topic_qa.py)."""
import unittest
from datetime import date

import formulas
import topic_qa
import trends


SAMPLE_GTRENDS_RSS = b"""<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0" xmlns:ht="https://trends.google.com/trending/rss">
  <channel>
    <item>
      <title>Voyager 1 thruster revival</title>
      <ht:approx_traffic>50,000+</ht:approx_traffic>
      <link>https://trends.google.com/trending/rss</link>
      <ht:news_item>
        <ht:news_item_title>NASA revives Voyager 1 backup thrusters after 20 years</ht:news_item_title>
        <ht:news_item_url>https://www.nasa.gov/missions/voyager-1-thrusters</ht:news_item_url>
      </ht:news_item>
      <ht:news_item>
        <ht:news_item_title>How Voyager 1 engineers fixed a 47-year-old spacecraft</ht:news_item_title>
        <ht:news_item_url>https://www.smithsonianmag.com/science-nature/voyager-1-thrusters</ht:news_item_url>
      </ht:news_item>
    </item>
  </channel>
</rss>
"""

SAMPLE_NASA_RSS = f"""<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0">
  <channel>
    <item>
      <title>NASA Revives Voyager 1 Backup Thrusters After Two Decades</title>
      <link>https://www.nasa.gov/news-release/voyager-1-backup-thrusters</link>
      <description>Engineers at JPL restored Voyager 1 roll thrusters 15 billion miles from Earth.</description>
      <pubDate>{date.today().strftime('%a, %d %b %Y 10:00:00 +0000')}</pubDate>
    </item>
  </channel>
</rss>
""".encode()


class TestTrendParsers(unittest.TestCase):
    def test_is_trusted_source(self):
        self.assertTrue(trends.is_trusted_source("https://www.nasa.gov/news/voyager"))
        self.assertTrue(trends.is_trusted_source("https://mit.edu/research/ai"))
        self.assertTrue(trends.is_trusted_source("https://www.smithsonianmag.com/history/roman-concrete"))
        self.assertTrue(trends.is_trusted_source("https://arxiv.org/abs/2501.00001"))
        self.assertFalse(trends.is_trusted_source("http://www.nasa.gov/insecure"))
        self.assertFalse(trends.is_trusted_source("https://www.nasa.gov/file.pdf"))
        self.assertFalse(trends.is_trusted_source("https://random-clickbait-blog.example/post"))

    def test_parse_google_trends_rss(self):
        items = trends.parse_google_trends_rss(SAMPLE_GTRENDS_RSS)
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["title"], "Voyager 1 thruster revival")
        self.assertEqual(items[0]["metric"], 50000)
        self.assertEqual(items[0]["url"], "https://www.nasa.gov/missions/voyager-1-thrusters")
        self.assertIn("https://www.smithsonianmag.com/science-nature/voyager-1-thrusters", items[0]["extra_urls"])

    def test_parse_edu_rss(self):
        items = trends.parse_edu_rss(SAMPLE_NASA_RSS, "nasa")
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["source"], "nasa")
        self.assertGreaterEqual(items[0]["score"], 80.0)

    def test_parse_hn_and_reddit(self):
        hn = trends.parse_hn_stories([
            {"id": 1, "type": "story", "title": "Why deep sea fish survive crushing pressure", "url": "https://www.nature.com/articles/1", "score": 320, "time": 1765900000},
            {"id": 2, "type": "story", "title": "Low score post", "url": "https://example.com", "score": 12},
        ])
        self.assertEqual(len(hn), 1)
        self.assertEqual(hn[0]["source"], "hacker_news")

        rd = trends.parse_reddit_listing({
            "data": {"children": [
                {"data": {"title": "TIL that Roman concrete heals its own cracks with seawater", "ups": 4200, "url": "https://www.smithsonianmag.com/roman-concrete", "permalink": "/r/todayilearned/1"}},
                {"data": {"title": "Pinned post", "ups": 9000, "stickied": True, "url": "https://reddit.com/x", "permalink": "/r/todayilearned/2"}},
            ]}
        }, "todayilearned")
        self.assertEqual(len(rd), 1)
        self.assertEqual(rd[0]["title"], "Roman concrete heals its own cracks with seawater")
        self.assertEqual(rd[0]["source"], "reddit:todayilearned")


class TestClusteringScoringAndMatching(unittest.TestCase):
    def test_cluster_multi_signal_and_score(self):
        sigs = trends.parse_google_trends_rss(SAMPLE_GTRENDS_RSS) + trends.parse_edu_rss(SAMPLE_NASA_RSS, "nasa")
        # Add a third matching signal with overlapping tokens
        sigs.append({
            "title": "Voyager 1 thruster revival by NASA engineers",
            "summary": "Backup thrusters on Voyager 1 restarted after 20 years in interstellar space.",
            "source": "reddit:space",
            "url": "https://www.reuters.com/science/voyager-1-thrusters",
            "extra_urls": [],
            "publisher": "reuters.com",
            "published_at": date.today().isoformat(),
            "metric": 2500,
            "metric_label": "2,500 upvotes on r/space",
            "score": 82.0,
        })
        clusters = trends.cluster_signals(sigs)
        # First and third share >=65% token overlap and merge; all trusted sources counted
        top = max((trends.score_trend(cl) for cl in clusters), key=lambda x: x["trend_score"])
        self.assertGreaterEqual(top["trusted_source_count"], 2)
        self.assertGreaterEqual(top["trend_score"], 70.0)
        self.assertIn("trusted sources", top["why_scored"])

    def test_match_channels_and_formula(self):
        channels = [
            {"id": "CH01", "name": "Space & Physics", "niche": "space", "description": "space planets NASA voyager physics", "strategy": {"wikipedia_categories": ["Spacecraft", "Astrophysics"], "excluded": ["astrology"]}},
            {"id": "CH02", "name": "World History", "niche": "history", "description": "ancient empires wars", "strategy": {"wikipedia_categories": ["Roman Empire"], "excluded": ["massacre"]}},
        ]
        cl = {"title": "Why Voyager 1 thrusters still work 15 billion miles from Earth", "summary": "NASA spacecraft physics discovery"}
        matched = trends.match_channels(cl, channels)
        self.assertEqual(matched[0], "CH01")

        flist = [
            {"id": "curiosity-gap-explainer"},
            {"id": "myth-bust-contrast"},
            {"id": "scale-shock-comparison"},
        ]
        self.assertEqual(trends.match_formula(cl, flist), "scale-shock-comparison")
        self.assertEqual(
            trends.match_formula({"title": "The common myth about Viking helmets is actually wrong", "summary": ""}, flist),
            "myth-bust-contrast",
        )


class TestOutlierExtractor(unittest.TestCase):
    def test_detect_outliers_and_extract_structure(self):
        videos = [
            {"video_id": "v1", "title": "Normal video 1", "views": 100_000, "duration_s": 600},
            {"video_id": "v2", "title": "Normal video 2", "views": 120_000, "duration_s": 540},
            {"video_id": "v3", "title": "Normal video 3", "views": 110_000, "duration_s": 480},
            {"video_id": "v4", "title": "Why 99% of People Get Quantum Tunneling Wrong", "views": 660_000, "duration_s": 720},
        ]
        outliers = trends.detect_outliers(videos, min_ratio=3.0, min_views=50_000)
        self.assertEqual(len(outliers), 1)
        self.assertEqual(outliers[0]["video_id"], "v4")
        self.assertGreaterEqual(outliers[0]["outlier_ratio"], 5.0)

        pat = trends.extract_structural_pattern(outliers[0])
        self.assertEqual(pat["hook_archetype"], "myth_bust")
        self.assertEqual(pat["title_pattern"], "numeric_anchor")
        self.assertEqual(pat["suggested_formula_id"], "myth-bust-contrast")


class TestFormulasAndTopicQA(unittest.TestCase):
    def test_resolve_bundle_and_prompts(self):
        formula = {
            "id": "scale-shock-comparison",
            "version": 1,
            "name": "Scale Shock Comparison",
            "hook_pattern": "scale_shock",
            "narrative_arc": "scale_escalation",
            "visual_style": "blender-3d",
            "title_pattern": "numeric_anchor",
            "audio_mood": "tense",
            "pacing_target": {"rehook_pct": 50},
            "spec": {
                "hook_guidance": "Lead with one verified number.",
                "arc_guidance": "Escalate the comparison.",
                "title_guidance": "Lead with a concrete numeric anchor.",
                "visual_format": "scale_comparison",
            },
        }
        cfg = {"templates": ["explainer", "story", "how_it_works", "what_if"], "hooks": ["question", "surprising_fact", "myth_vs_reality", "imagine", "countdown"], "style_arms": True}
        # Unlocked channel adopts formula visual_style
        b1 = formulas.resolve_bundle(formula, cfg, {"style": "vox-explainer", "lock_style": False}, available_styles=["vox-explainer", "blender-3d"])
        self.assertEqual(b1["template"], "how_it_works")
        self.assertEqual(b1["hook_type"], "surprising_fact")
        self.assertEqual(b1["style"], "blender-3d")
        self.assertEqual(b1["audio_mood"], "tense")

        # Locked channel (like CH06) keeps its locked style
        b2 = formulas.resolve_bundle(formula, cfg, {"style": "dialogue-3d", "lock_style": True}, available_styles=["vox-explainer", "blender-3d", "dialogue-3d"])
        self.assertEqual(b2["style"], "dialogue-3d")

        lines = formulas.formula_prompt_block(formula)
        self.assertTrue(any("Scale Shock Comparison" in ln for ln in lines))
        self.assertTrue(any("50%" in ln for ln in lines))
        self.assertIn("numeric anchor", formulas.title_prompt_hint(formula).lower())

    def test_topic_qa_accepts_trend_radar_without_wikipedia(self):
        rules = {"min_demand_score": 40, "min_article_bytes": 4000, "sensitive": ["suicide"], "not_advertiser_friendly": ["gore"]}
        bd = {
            "source": "trend_radar",
            "trusted_sources": ["https://www.nasa.gov/a", "https://www.smithsonianmag.com/b"],
            "components": {"demand": {"score": 78}, "originality": {"score": 92}},
        }
        passed, status, reasons, checks = topic_qa.check("Voyager 1 thruster revival", bd, n_sources=2, rules=rules)
        self.assertTrue(passed, f"Expected pass, got reasons={reasons}")
        self.assertEqual(status, "candidate")
        self.assertTrue(checks["enough_material"])


if __name__ == "__main__":
    unittest.main()
