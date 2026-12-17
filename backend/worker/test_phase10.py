"""Unit tests for Phase 10: Edutainment Craft Upgrade."""
import json
import sys
import unittest
from pathlib import Path

import media_anchors
import script_revision
import sound
import speech

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "worker" / "mac"))
sys.path.insert(0, str(ROOT / "scripts"))
import scene_design  # noqa: E402


class TestDualValueScriptRubric(unittest.TestCase):
    def test_mid_rehook_and_clear_takeaway_checks(self):
        sheet = {
            "topic": "Roman Concrete",
            "source_url": "https://en.wikipedia.org/wiki/Roman_concrete",
            "facts": [
                "Roman harbors built 2,000 years ago still stand in pounding seawater.",
                "Modern Portland cement corrodes within 50 years in saltwater.",
                "Quicklime clasts react with infiltrating seawater to recrystallize calcium carbonate and seal cracks.",
            ],
            "numbers": ["2000", "50"],
        }
        good_reply = json.dumps({
            "hook": "Roman concrete gets stronger in seawater after 2,000 years.",
            "turn": "Modern steel-reinforced cement crumbles in 50 years, yet Roman piers keep healing themselves.",
            "problem": "For decades engineers assumed hot-mixed lime chunks were just sloppy Roman mixing.",
            "solution": "When tiny cracks open, seawater dissolves those quicklime clasts and recrystallizes calcium carbonate right inside the gap, sealing the stone automatically.",
            "close": "What looked like a mixing flaw was actually self-healing chemistry.",
            "claims": [
                {"claim": "Roman concrete gets stronger in seawater after 2,000 years.", "fact": 1},
                {"claim": "Modern steel-reinforced cement crumbles in 50 years", "fact": 2},
                {"claim": "seawater dissolves those quicklime clasts and recrystallizes calcium carbonate right inside the gap", "fact": 3},
            ],
        })
        _, _, _, checks = script_revision.parse(good_reply, sheet, max_hook=12, strict_rubric=True)
        self.assertTrue(checks["mid_rehook"])
        self.assertTrue(checks["clear_takeaway"])
        self.assertTrue(all(checks.values()), f"Expected all checks to pass: {checks}")

        weak_reply = json.dumps({
            "hook": "Roman concrete is old.",
            "turn": "Crazy twist.",
            "problem": "Water hits it.",
            "solution": "Lime seals it.",
            "close": "Cool fact.",
            "claims": [{"claim": "Roman concrete is old.", "fact": 1}],
        })
        _, _, _, weak_checks = script_revision.parse(weak_reply, sheet, max_hook=12, strict_rubric=True)
        self.assertFalse(weak_checks["mid_rehook"])
        self.assertFalse(weak_checks["clear_takeaway"])


class TestSpokenTTSNormalization(unittest.TestCase):
    def test_units_percentages_currency_and_acronyms(self):
        s = "Voyager 1 is 173.02 AU away, running on 50% power with $4.2 billion in AI and DNA research on CO2."
        spoken = speech.spoken_text(s)
        self.assertIn("173.02 astronomical units", spoken)
        self.assertIn("50 percent", spoken)
        self.assertIn("4.2 billion dollars", spoken)
        self.assertIn("A I", spoken)
        self.assertIn("D N A", spoken)
        self.assertIn("C O 2", spoken)

        self.assertEqual(speech._spoken_subtokens("50%"), ["50", "percent"])
        self.assertEqual(speech._spoken_subtokens("10x"), ["10", "times"])
        self.assertEqual(speech._spoken_subtokens("AI"), ["A", "I"])
        self.assertEqual(speech._spoken_subtokens("GHz", "3.5"), ["gigahertz"])


class TestEducationalBlenderGraphics(unittest.TestCase):
    def test_all_five_edu_graphics_expand_and_camera_passes_through(self):
        for kind in scene_design.EDU_GRAPHICS:
            objs = scene_design.expand_edu_graphic({"kind": kind, "values": [0.2, 0.7, 1.0], "nodes": 4, "active": 2})
            self.assertGreaterEqual(len(objs), 3, f"{kind} should expand into multiple primitives")
            for o in objs:
                self.assertIn(o["shape"], scene_design.SHAPES)
                self.assertIn(o["motion"], scene_design.MOTIONS)

        reply = {
            "scenes": [{
                "scene": 1,
                "shows": "Comparison bar chart of orbital speeds",
                "floor": True,
                "camera": "push-in",
                "edu_graphics": [{"kind": "comparison_bars", "values": [0.3, 1.0], "active": 1}],
                "objects": [],
            }]
        }
        sanitized = scene_design.sanitize(reply, [1])
        self.assertEqual(sanitized[0]["camera"], "push-in")
        self.assertGreaterEqual(len(sanitized[0]["objects"]), 3)


class TestMediaAnchorsAndSound(unittest.TestCase):
    def test_public_domain_filter_and_parsers(self):
        self.assertTrue(media_anchors.is_public_domain_license("CC0"))
        self.assertTrue(media_anchors.is_public_domain_license("Public domain"))
        self.assertFalse(media_anchors.is_public_domain_license("CC BY-NC-SA 4.0"))

        nasa = media_anchors.parse_nasa_results({
            "collection": {"items": [{
                "data": [{"nasa_id": "PIA12345", "title": "Voyager Golden Record", "center": "JPL"}],
                "links": [{"render": "image", "href": "https://images-assets.nasa.gov/image/PIA12345/PIA12345~thumb.jpg"}],
            }]}
        })
        self.assertEqual(len(nasa), 1)
        self.assertIn("NASA", nasa[0]["attribution"])

        wm = media_anchors.parse_wikimedia_results({
            "query": {"pages": {
                "1": {"title": "File:Colosseum.jpg", "imageinfo": [{"thumburl": "https://upload.wikimedia.org/c.jpg", "descriptionurl": "https://commons.wikimedia.org/wiki/File:Colosseum.jpg", "extmetadata": {"LicenseShortName": {"value": "CC0"}, "Artist": {"value": "Jane Doe"}}}]},
                "2": {"title": "File:Copyrighted.jpg", "imageinfo": [{"thumburl": "https://upload.wikimedia.org/x.jpg", "extmetadata": {"LicenseShortName": {"value": "CC BY-ND 4.0"}}}]},
            }}
        })
        self.assertEqual(len(wm), 1)
        self.assertIn("Jane Doe", wm[0]["attribution"])

    def test_sound_mood_map_and_midpoint_riser(self):
        self.assertEqual(sound.MOOD_MAP["wonder"], "curious")
        self.assertEqual(sound.MOOD_MAP["tension"], "tense")
        self.assertEqual(sound.MOOD_MAP["documentary"], "warm")
        self.assertEqual(sound.MOOD_MAP["upbeat_curiosity"], "upbeat")

        cues = sound.cue_times([(0.0, 4.0), (4.0, 9.0), (9.0, 14.0), (14.0, 20.0)], accent_times=[6.5])
        kinds = [k for k, _ in cues]
        self.assertEqual(kinds[0], "sfx_hit")
        self.assertIn("sfx_riser", kinds)
        self.assertIn("sfx_whoosh", kinds)
        self.assertIn("sfx_pop", kinds)


if __name__ == "__main__":
    unittest.main()
