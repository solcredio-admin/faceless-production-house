import copy
import json
import unittest
from string import Template

import style_registry as sr

SCHEMA = json.loads((sr.STYLES / "schema.json").read_text())


class Styles(unittest.TestCase):
    def test_every_folder_is_registered_and_loads(self):
        ids = sr.find()
        self.assertEqual(sorted(ids), sorted(p.name for p in sr.STYLES.iterdir() if p.is_dir() and not (p / "DRAFT").exists()))
        for style_id in ids:
            self.assertEqual(sr.load(style_id)["id"], style_id)

    def test_motion_templates_only_use_known_placeholders(self):
        keys = ["bg", "text", "accent", "secondary"]
        values = dict.fromkeys(keys + [k + "_ass" for k in keys] + ["font_display", "font_body"], "x")
        for path in [*sr.STYLES.glob("*/motion/*.txt"), *sr.STYLES.glob("*/motion/*.ass")]:
            Template(path.read_text()).substitute(values)

    def test_bad_style_is_rejected(self):
        good = json.loads((sr.STYLES / "flat-2d" / "style.json").read_text())
        for key, value in [("aspect_ratio", "16:9"), ("render_engine", "workbench"), ("transitions", []), ("extra", 1)]:
            bad = copy.deepcopy(good)
            bad[key] = value
            with self.assertRaises(ValueError, msg=key):
                sr.validate(bad, SCHEMA)
        del good["voiceover"]
        with self.assertRaisesRegex(ValueError, "voiceover"):
            sr.validate(good, SCHEMA)
        with self.assertRaises(ValueError):
            sr.load("../secrets")

    def test_every_style_has_trends(self):
        for style_id in sr.find():
            text = (sr.STYLES / style_id / "trends.md").read_text()
            for part in ("Checked: ", "## Sources", "## SFX presets", "## VFX presets"):
                self.assertIn(part, text, style_id)

    def test_find_ranks_by_tag_overlap(self):
        self.assertEqual(sr.find("history", "places")[0], "flat-2d")
        self.assertEqual(sr.find("no-such-tag"), [])

    def test_no_dashes_and_reference_is_notes_only(self):
        for path in sr.STYLES.rglob("*"):
            if path.is_file() and path.name != ".DS_Store":
                self.assertNotRegex(path.read_text(), "[—–]", str(path))
                if "reference" in path.parts:
                    self.assertEqual(path.suffix, ".md", str(path))


if __name__ == "__main__":
    unittest.main()
