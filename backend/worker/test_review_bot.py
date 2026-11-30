import json
import unittest

from review_bot import parse_judgment, review_messages


TAGS = {
    "good_visuals": {"positive": True, "guidance": "Keep context-matched visuals."},
    "good_pacing": {"positive": True},
    "weak_hook": {"positive": False, "guidance": "Open quickly with a strong hook."},
    "factual_error": {"positive": False},
}


class Judgment(unittest.TestCase):
    def test_confident_supported_decision_is_accepted(self):
        raw = json.dumps({"decision": "approve", "confidence": 0.95,
                          "reasons": ["good_pacing"], "notes": "The narration is clear and passes QA."})
        self.assertEqual(parse_judgment(raw, TAGS)["decision"], "approve")

    def test_low_confidence_or_mismatched_reason_abstains(self):
        low = json.dumps({"decision": "reject", "confidence": 0.7,
                          "reasons": ["weak_hook"], "notes": "The hook may be slow."})
        mismatch = json.dumps({"decision": "approve", "confidence": 0.99,
                               "reasons": ["weak_hook"], "notes": "The hook may be slow."})
        self.assertEqual(parse_judgment(low, TAGS)["decision"], "abstain")
        self.assertEqual(parse_judgment(mismatch, TAGS)["decision"], "abstain")

    def test_unparseable_or_unknown_tags_abstain(self):
        invalid = json.dumps({"decision": "reject", "confidence": 1.0,
                              "reasons": ["invented"], "notes": "Unsupported reason."})
        self.assertEqual(parse_judgment("not json", TAGS)["decision"], "abstain")
        self.assertEqual(parse_judgment(invalid, TAGS)["decision"], "abstain")


class Prompt(unittest.TestCase):
    def test_includes_owner_guidance_and_admits_no_frame_access(self):
        messages = review_messages([("CH04", "reject", ["visuals"], "Footage did not match.")],
                                   {"script": "Example.", "scenes": []}, TAGS)
        prompt = "\n".join(m["content"] for m in messages)
        self.assertIn("P-0009", prompt)
        self.assertIn("no video frames", prompt)
        self.assertIn("Footage did not match.", prompt)


if __name__ == "__main__":
    unittest.main()
