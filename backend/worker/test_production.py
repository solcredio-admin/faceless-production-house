import unittest
from production import clean_script, explicit, generation_targets, script_qa, specificity

CFG = {"short": {"min_words": 5, "max_words": 60, "target_words": 20}, "banned_phrases": ["in this video"], "max_script_similarity": 0.45}
SHEET = {"numbers": ["1901", "2"]}

class Clean(unittest.TestCase):
    def test_strips_headings_timestamps_and_preamble(self):
        raw = "Okay, here's a script:\n**(0-5 seconds) Hook:** Ever wondered why?\n**Closing:** That's it."
        self.assertEqual(clean_script(raw), "Ever wondered why? That's it.")

    def test_no_em_or_en_dashes(self):
        self.assertEqual(clean_script("It was fast\u2014really fast \u2013 and cheap."), "It was fast, really fast, and cheap.")

    def test_sentence_splitter_keeps_initials_and_titles_together(self):
        from production import sentences
        got = sentences("The current CEO of FTX is John J. Ray III, who recovers funds. Dr. Price scanned all 82 fragments in 1971.")
        self.assertEqual(len(got), 2)
        self.assertIn("John J. Ray III", got[0])
        self.assertIn("Dr. Price", got[1])


class QA(unittest.TestCase):
    def test_untraceable_number_fails(self):
        ok, checks, stray = script_qa("Found in 1901 by divers, it has 37 gears and still puzzles us.", SHEET, CFG, 0.1)
        self.assertFalse(ok); self.assertFalse(checks["numbers_traceable"]); self.assertEqual(stray, ["37"])

    def test_good_script_passes(self):
        ok, checks, _ = script_qa("Divers found it in 1901. Two thousand years old, it still puzzles everyone.", SHEET, CFG, 0.1)
        self.assertTrue(ok, checks)

    def test_meta_narration_fails(self):
        self.assertFalse(script_qa("You'd learn how feedback loops work in 1901.", SHEET, CFG, 0.1)[1]["no_meta_narration"])
        self.assertTrue(script_qa("Feedback loops ran water clocks in 1901.", SHEET, CFG, 0.1)[1]["no_meta_narration"])

    def test_explicit_wording_fails_but_ordinary_history_and_science_pass(self):
        # lines from real scripts; the first is the one that reached the upload queue
        for bad in ("Nano Banana 3 let me strip myself without typing a word.", "just enough to expose pubic area",
                    "Workers saw explicit footage.", "He killed himself in 1931."):
            self.assertTrue(explicit(bad), bad)
            self.assertFalse(script_qa(bad, SHEET, CFG, 0.1)[1]["not_explicit"])
        for fine in ("Tiny particles kill 8 million people yearly.", "He was tortured into admitting it.", "tweets about drugs and addiction",
                     "Visible to the naked eye.", "The sex of the offspring", "A grapeshot shell struck Essex.", "The bill was stripped of its clauses.", ""):
            self.assertEqual(explicit(fine), [], fine)

    def test_banned_phrase_and_repetition_fail(self):
        self.assertFalse(script_qa("In this video we look at a very old machine.", SHEET, CFG, 0.1)[1]["no_banned_phrases"])
        self.assertFalse(script_qa("A very old machine found by divers long ago.", SHEET, CFG, 0.9)[1]["not_repetitive"])

class Specificity(unittest.TestCase):
    def test_counts_names_and_numbers_not_sentence_starts(self):
        self.assertEqual(specificity("The ship sank in 1912. It carried Astor and Guggenheim."), 30.0)

    def test_channel_profile_applies(self):
        prof = {"min_words": 5, "max_words": 60, "max_hook_words": 3, "min_specificity": 50}
        ok, checks, _ = script_qa("Divers found it in 1901. Two thousand years old, it still puzzles everyone.", SHEET, CFG, 0.1, prof)
        self.assertFalse(checks["short_hook"]); self.assertFalse(checks["specific"])

    def test_learned_profile_sets_generation_targets(self):
        profile, target = generation_targets(CFG, {
            "min_words": 10, "max_words": 15, "max_hook_words": 8, "min_specificity": 4,
        })
        self.assertEqual(target, 15)
        self.assertEqual(profile["max_hook_words"], 8)
        self.assertEqual(profile["min_specificity"], 4)


class DialogueAndDirectNews(unittest.TestCase):
    def test_parse_dialogue_and_validation(self):
        from production import dialogue_ok, parse_dialogue
        raw = (
            "HOST: Agy, why did Claude just get computer use?\n"
            "AGY: Because the model can now see your screen and click buttons on its own.\n"
            "AGY: That saves hours of boring clicks every day.\n"
            "HOST: Sounds helpful, so what is the catch?\n"
            "AGY: Automation bias kicks in fast\u2014people stop checking the screen.\n"
        )
        full, turns = parse_dialogue(raw, partner_name="Agy")
        self.assertEqual([t["speaker"] for t in turns], ["A", "B", "A", "B"])
        self.assertEqual([t["name"] for t in turns], ["Host", "Agy", "Host", "Agy"])
        self.assertNotIn("HOST:", full)
        self.assertNotIn("AGY:", full)
        self.assertNotIn("\u2014", turns[-1]["text"])
        self.assertIn("saves hours", turns[1]["text"])
        self.assertTrue(dialogue_ok(turns, partner_name="Agy"))
        self.assertFalse(dialogue_ok(turns[:2], partner_name="Agy"))

    def test_direct_news_fact_sheet_uses_summary_without_wikipedia(self):
        from unittest.mock import patch
        import production
        bd = {
            "direct_news": True,
            "news_url": "https://example.invalid/blocked-host",
            "news_summary": (
                "OpenAI released a new autonomous agent mode that browses and books tasks in 12 seconds. "
                "The tool reads live pages and executes multi-step workflows automatically. "
                "Psychologists warn automation bias rises when users stop auditing delegated clicks."
            ),
            "published_at": "2026-12-17",
        }
        with patch.object(production, "wiki", return_value={"query": {"pages": []}}):
            sheet = production.fact_sheet("Autonomous AI agents ship", None, bd=bd)
        self.assertIn("12 seconds", sheet["facts"][0])
        self.assertIn("12", sheet["numbers"])


if __name__ == "__main__":
    unittest.main()
