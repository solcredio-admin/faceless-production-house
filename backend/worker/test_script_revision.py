import json, os, unittest
from types import SimpleNamespace as NS
from unittest import mock

import llm
import script_revision
from script_revision import hook_limit, messages, parse, select_facts

SHEET = {"facts": ["It was found in 1901.", "The device has 30 gears."], "numbers": ["1901", "30"]}


def reply(**over):
    d = {"hook": "Divers found a computer.", "turn": "It was ancient.", "problem": "Nobody could read it.",
         "solution": "It has 30 gears.", "close": "Someone built it.",
         "claims": [{"claim": "It has 30 gears.", "fact": 2}]}
    return json.dumps({**d, **over})


class Parse(unittest.TestCase):
    def test_good_reply_passes_and_carries_the_fact_line(self):
        script, parts, claims, checks = parse(reply(), SHEET, 8)
        self.assertTrue(all(checks.values()), checks)
        self.assertEqual(claims[0]["line"], "The device has 30 gears.")
        self.assertTrue(script.startswith("Divers found a computer. It was ancient."))

    def test_number_cited_to_the_wrong_line_fails(self):
        checks = parse(reply(claims=[{"claim": "It has 30 gears.", "fact": 1}]), SHEET, 8)[3]
        self.assertFalse(checks["claim_numbers_match"])

    def test_uncited_number_missing_line_and_invented_quote_fail(self):
        self.assertFalse(parse(reply(claims=[{"claim": "It was ancient.", "fact": 1}]), SHEET, 8)[3]["numbers_claimed"])
        self.assertFalse(parse(reply(claims=[{"claim": "It has 30 gears.", "fact": 9}]), SHEET, 8)[3]["claims_cited"])
        self.assertFalse(parse(reply(claims=[{"claim": "It sank.", "fact": 1}]), SHEET, 8)[3]["claims_in_script"])

    def test_long_hook_dashes_and_non_json(self):
        self.assertFalse(parse(reply(hook="one two three four five six seven eight nine."), SHEET, 8)[3]["hook_3s"])
        self.assertNotIn("\u2014", parse(reply(turn="Old\u2014very old."), SHEET, 8)[0])
        self.assertEqual(parse("Sure, here is a script.", SHEET, 8)[3], {"structure": False})
        self.assertEqual(hook_limit({"pacing": {"words_per_minute": 175}}, {"max_hook_words": 18}), 8)

class Claude(unittest.TestCase):
    def test_request_has_no_temperature_and_system_is_separate(self):
        reply = NS(stop_reason="end_turn", content=[NS(type="text", text="{}")], usage=NS(input_tokens=3, output_tokens=2))
        cfg = {"model": "claude-opus-5-5", "api_key_env": "ANTHROPIC_API_KEY"}
        with mock.patch("anthropic.Anthropic") as client, mock.patch.dict(os.environ, {"ANTHROPIC_API_KEY": "test"}):
            create = client.return_value.beta.messages.create
            create.return_value = reply
            out = llm._anthropic(cfg, [{"role": "system", "content": "s"}, {"role": "user", "content": "u"}], {"type": "object"})
        sent = create.call_args.kwargs
        self.assertEqual(out[:3], ("{}", 3, 2))
        self.assertEqual((sent["system"], sent["messages"]), ("s", [{"role": "user", "content": "u"}]))
        self.assertNotIn("temperature", sent)
        self.assertEqual(sent["output_config"]["format"]["type"], "json_schema")


class FactCompaction(unittest.TestCase):
    def test_select_facts_caps_count_and_preserves_original_line_numbers(self):
        facts = [f"Generic background sentence {i}." for i in range(1, 36)]
        facts[24] = "In 1977 NASA launched Voyager 1 with 24 plutonium spheres."
        facts[33] = "Smithsonian confirmed the 87.7 year half-life."
        picked = select_facts(facts, max_facts=10, second_count=2)
        self.assertEqual(len(picked), 10)
        ids = [i for i, _ in picked]
        self.assertEqual(ids, sorted(ids))
        self.assertIn(1, ids)
        self.assertIn(25, ids)  # high-signal numeric fact kept with its real 1-based line number
        self.assertIn(34, ids)  # second-source line kept

    def test_messages_includes_angle_audience_and_compact_fact_numbers(self):
        sheet = {"topic": "Voyager 1", "source_url": "https://example.org", "facts": [f"Line {i}." for i in range(1, 31)], "second_count": 2}
        style = {"name": "Vox", "pacing": {"words_per_minute": 175, "tempo": "brisk"}}
        prof = {"min_words": 110, "max_words": 180, "max_hook_words": 12, "min_specificity": 5}
        msgs = messages(sheet, None, style, prof, 150, max_facts=10, angle_hint="compare scales", audience=['Openings that kept viewers watching: "A."'])
        self.assertIn("compare scales", msgs[1]["content"])
        self.assertIn("Openings that kept viewers watching", msgs[1]["content"])
        self.assertIn("[30] Line 30.", msgs[1]["content"])

    def test_generate_records_specificity_on_attempts(self):
        sheet = {"topic": "Voyager 1", "source_url": "https://example.org",
                 "facts": ["In 1977 NASA launched Voyager 1.", "Voyager 1 has 30 instruments and reached Jupiter in 1979."],
                 "numbers": ["1977", "1", "30", "1979"]}
        good = json.dumps({
            "hook": "NASA launched Voyager 1 in 1977.",
            "turn": "Then engineers noticed something strange near Jupiter in 1979.",
            "problem": "Nobody knew if 30 instruments would survive deep space.",
            "solution": "Voyager 1 used a gravity assist around Jupiter in 1979 to reach the outer solar system intact.",
            "close": "That 1977 spacecraft is still talking today.",
            "claims": [
                {"claim": "NASA launched Voyager 1 in 1977.", "fact": 1},
                {"claim": "Voyager 1 used a gravity assist around Jupiter in 1979", "fact": 2},
                {"claim": "30 instruments", "fact": 2},
            ],
        })
        style = {"name": "Vox", "pacing": {"words_per_minute": 175, "tempo": "brisk"}}
        prof = {"min_words": 20, "max_words": 180, "max_hook_words": 12, "min_specificity": 1.0}
        cfg = {"banned_phrases": [], "max_script_similarity": 0.9, "short": {"min_words": 20, "max_words": 180, "target_words": 60}}
        with mock.patch.object(script_revision.style_registry, "load", return_value=style), \
             mock.patch.object(script_revision.llm, "complete", return_value=(good, {"provider": "test"})):
            ok, log = script_revision.generate(None, sheet, None, "vox-explainer", cfg, prof, 60, attempts=1)
        self.assertTrue(ok, log)
        self.assertIn("specificity", log[-1])
        self.assertGreater(log[-1]["specificity"], 0)


if __name__ == "__main__":
    unittest.main()
