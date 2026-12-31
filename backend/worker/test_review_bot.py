import json
import unittest
from contextlib import nullcontext
from unittest import mock

import review_bot
from review_bot import approval_gate, automated_outcome, parse_judgment, review_messages, select_training


TAGS = {
    "good_visuals": {"positive": True, "guidance": "Keep context-matched visuals."},
    "good_pacing": {"positive": True},
    "weak_hook": {"positive": False, "guidance": "Open quickly with a strong hook."},
    "factual_error": {"positive": False},
}


class Judgment(unittest.TestCase):
    def test_confident_supported_decision_is_accepted(self):
        raw = json.dumps({"decision": "approve", "confidence": 0.99,
                          "reasons": ["good_pacing"], "notes": "The narration is clear and passes QA."})
        self.assertEqual(parse_judgment(raw, TAGS)["decision"], "approve")

    def test_unsure_approval_abstains_but_a_rejection_keeps_its_reasons(self):
        low = json.dumps({"decision": "reject", "confidence": 0.7,
                          "reasons": ["weak_hook"], "notes": "The hook may be slow."})
        mismatch = json.dumps({"decision": "approve", "confidence": 0.99,
                               "reasons": ["weak_hook"], "notes": "The hook may be slow."})
        kept = parse_judgment(low, TAGS)
        self.assertEqual((kept["decision"], kept["reasons"]), ("reject", ["weak_hook"]))
        self.assertEqual(parse_judgment(mismatch, TAGS)["decision"], "abstain")

    def test_stricter_confidence_and_unseen_media_cannot_approve(self):
        borderline = json.dumps({"decision": "approve", "confidence": 0.97,
                                 "reasons": ["good_pacing"], "notes": "The narration is clear."})
        unseen = json.dumps({"decision": "approve", "confidence": 0.99,
                             "reasons": ["good_visuals"], "notes": "The visuals look relevant."})
        self.assertEqual(parse_judgment(borderline, TAGS)["decision"], "abstain")
        self.assertEqual(parse_judgment(unseen, TAGS)["decision"], "abstain")

    def test_automated_mode_rejects_unresolved_reviews(self):
        outcome = automated_outcome({"decision": "abstain", "confidence": 0.4,
                                     "reasons": [], "notes": "Visual quality is unavailable."})
        self.assertEqual(outcome["decision"], "reject")
        self.assertEqual(outcome["confidence"], 0.4)
        self.assertIn("strict publish bar", outcome["notes"])
        self.assertTrue(outcome["reasons"])
        unreadable = parse_judgment('{"decision": "reject", "confidence": 0.9, "reasons": ["weak_hook"], "notes": "cut of', TAGS)
        self.assertEqual(automated_outcome(unreadable)["decision"], "abstain")  # never rejected without a reason
        approved = {"decision": "approve", "confidence": 0.99, "reasons": ["good_pacing"], "notes": "Strong."}
        self.assertIs(automated_outcome(approved), approved)

    def test_unparseable_or_unknown_tags_abstain(self):
        invalid = json.dumps({"decision": "reject", "confidence": 1.0,
                              "reasons": ["invented"], "notes": "Unsupported reason."})
        self.assertEqual(parse_judgment("not json", TAGS)["decision"], "abstain")
        self.assertEqual(parse_judgment(invalid, TAGS)["decision"], "abstain")


    def test_the_model_must_answer_with_a_decision_and_a_reason(self):
        schema = review_bot.reply_schema(TAGS)
        self.assertEqual(schema["type"], "object")   # Agy and Claude refuse any other root
        approve, reject = schema["properties"]["verdict"]["anyOf"]
        for variant, decision, positive in ((approve, "approve", True), (reject, "reject", False)):
            self.assertEqual(variant["properties"]["decision"]["enum"], [decision])
            self.assertEqual(variant["properties"]["reasons"]["minItems"], 1)
            names = variant["properties"]["reasons"]["items"]["enum"]
            self.assertTrue(names)
            self.assertEqual({bool(TAGS[t].get("positive")) for t in names}, {positive})


class ApprovalGate(unittest.TestCase):
    TECHNICAL = {"checks": {
        "resolution": True, "aspect_9_16": True, "fps": True, "duration": True,
        "audio_present": True, "loudness": True, "true_peak": True, "no_black_frames": True,
        "no_frozen_frames": True, "size": True, "subtitles": True,
    }}
    SUBTITLES = {"sync_ok": True, "within_audio": True, "reading_speed_ok": True, "line_length_ok": True}

    def test_all_critical_checks_are_required(self):
        self.assertIsNone(approval_gate(True, self.TECHNICAL, self.SUBTITLES))
        bad_subtitles = {**self.SUBTITLES, "reading_speed_ok": False}
        self.assertEqual(approval_gate(True, self.TECHNICAL, bad_subtitles), "Subtitle check did not pass: reading speed.")
        missing_check = {"checks": {"resolution": True}}
        self.assertIn("technical", approval_gate(True, missing_check, self.SUBTITLES).lower())


class Training(unittest.TestCase):
    def test_examples_emphasize_corrections_and_keep_rare_approvals(self):
        rows = [("CH", "approve", [], "accepted")]
        rows += [("CH", "reject", [], f"rejected {i}") for i in range(7)]
        rows += [("CH", "approve", [], "accepted earlier")]
        selected = select_training(rows)
        self.assertEqual(sum(row[1] == "approve" for row in selected), 2)
        self.assertEqual(sum(row[1] != "approve" for row in selected), 6)
        self.assertEqual([row[3] for row in selected if row[1] != "approve"][-1], "rejected 5")


class Prompt(unittest.TestCase):
    def test_includes_owner_guidance_and_admits_no_frame_access(self):
        messages = review_messages([("CH04", "reject", ["visuals"], "Footage did not match.")],
                                   {"script": "Example.", "scenes": []}, TAGS)
        prompt = "\n".join(m["content"] for m in messages)
        self.assertIn("P-0009", prompt)
        self.assertIn("no video frames", prompt)
        self.assertIn("approval is rare", prompt)
        self.assertIn("confidence >= 0.98", prompt)
        self.assertIn("Footage did not match.", prompt)

    def test_quality_bot_does_not_decide_during_human_review_window(self):
        connection = mock.Mock()
        connection.execute.return_value.fetchone.side_effect = [
            ({"enabled": True},),
            ("awaiting_review", "CH01", "History", "Topic", 80, False),
        ]
        with (
            mock.patch.object(review_bot, "db", return_value=nullcontext(connection)),
            mock.patch.object(review_bot.llm, "complete") as complete,
        ):
            result = review_bot.review({"production_id": "P-2026-0001"})

        self.assertEqual(result["decision"], "waiting")
        complete.assert_not_called()


if __name__ == "__main__":
    unittest.main()
