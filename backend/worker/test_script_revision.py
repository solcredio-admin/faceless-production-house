import json, os, unittest
from types import SimpleNamespace as NS
from unittest import mock

import llm
from script_revision import hook_limit, parse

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


if __name__ == "__main__":
    unittest.main()
