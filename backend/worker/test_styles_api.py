import json, shutil, sys, tempfile, unittest
from collections import Counter
from contextlib import nullcontext
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
import numpy as np

import llm
import sandbox
import style_from_reference as sfr
import style_registry
import styles_api

ANALYSIS = {"width": 1080, "height": 1920, "duration_s": 30.0, "has_audio": True, "cuts": 9, "cuts_per_minute": 18.0,
            "shot_lengths": [2.0, 3.0, 4.0], "palette": {"bg": "#101010", "text": "#ffffff", "accent": "#ff3366", "secondary": "#33aaff"},
            "transitions": Counter({"cut": 8, "crossfade": 1}), "motion": Counter({"static": 5, "pan-left": 2}), "clusters": [["#101010", 0.6]],
            "text": None, "loudness": None, "transients_per_10s": 6.0, "transients_on_cuts": 3}


class StylesFromReference(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="fph-styles-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.extra = self.tmp / "extra"
        self.extra.mkdir()
        self.addCleanup(mock.patch.object(style_registry, "EXTRA", self.extra).stop)
        mock.patch.object(style_registry, "EXTRA", self.extra).start()
        self.sandbox = self.tmp / "sandbox"
        self.sandbox.mkdir()
        mock.patch.object(sandbox, "DIR", self.sandbox).start()
        self.addCleanup(mock.patch.stopall)

    def test_numbers_survive_the_sandbox_boundary(self):
        raw = {"a": np.float32(1.5), "b": [np.int64(2)], "c": Counter({"cut": 2}), "d": (1, 2)}
        self.assertEqual(json.loads(json.dumps(raw, default=sandbox._plain)), {"a": 1.5, "b": [2], "c": {"cut": 2}, "d": [1, 2]})

    def run_job(self, analysis=ANALYSIS):
        def fake_download(url, folder, extra=()):
            self.assertIn("--match-filter", extra)
            out = Path(folder) / "ref.mp4"
            out.write_bytes(b"not a real video")
            return out
        with mock.patch.object(styles_api, "probe_duration", lambda url: 30.0), mock.patch.object(sfr, "download", fake_download), \
                mock.patch.object(sandbox, "call", lambda folder, n, op: {"analysis": json.loads(json.dumps(analysis))}):
            return styles_api.run_reference({"url": "https://example.com/v", "style_id": "ref-20261216-101010"})

    def test_job_writes_a_draft_and_removes_the_download(self):
        self.assertEqual(self.run_job(), {"style_id": "ref-20261216-101010"})
        self.assertEqual(list(self.sandbox.iterdir()), [])                       # the video is gone
        self.assertEqual([d["id"] for d in styles_api.drafts()], ["ref-20261216-101010"])
        self.assertNotIn("ref-20261216-101010", style_registry.find())           # a draft is not usable yet

    def test_approve_registers_it_and_it_loads_without_touching_the_repo_registry(self):
        self.run_job()
        before = (style_registry.STYLES / "registry.json").read_text()
        styles_api.approve(sfr, "ref-20261216-101010", ["punchy", "tech"], "Fast explainers about tech and money")
        self.assertIn("ref-20261216-101010", style_registry.find("punchy"))
        self.assertEqual(style_registry.load("ref-20261216-101010")["shot_length_s"]["min"], 2.2)
        self.assertEqual((style_registry.STYLES / "registry.json").read_text(), before)
        self.assertNotIn("TODO", (self.extra / "ref-20261216-101010" / "SKILL.md").read_text())
        self.assertEqual(styles_api.drafts(), [])

    def test_too_long_is_refused_before_downloading(self):
        with mock.patch.object(styles_api, "probe_duration", lambda url: 140.0 + sandbox.MAX_REFERENCE_S), \
                mock.patch.object(sfr, "download", side_effect=AssertionError("must not download")):
            with self.assertRaisesRegex(RuntimeError, "limit is"):
                styles_api.run_reference({"url": "https://example.com/v", "style_id": "ref-20261216-101011"})

    def test_bad_inputs_are_refused(self):
        self.run_job()
        with self.assertRaises(ValueError):
            styles_api.approve(sfr, "ref-20990101-000000", ["x"], "Nothing here at all")
        with self.assertRaises(RuntimeError):                                      # same id again
            self.run_job()


try:
    import httpx  # noqa: F401  (FastAPI's TestClient needs it; a dev-only dependency)
except ImportError:
    httpx = None


@unittest.skipIf(httpx is None, "httpx not installed")
class Upload(unittest.TestCase):
    def setUp(self):
        from fastapi import FastAPI
        from fastapi.testclient import TestClient
        self.tmp = Path(tempfile.mkdtemp(prefix="fph-styles-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        for name, value in (("EXTRA", self.tmp / "extra"), ("DIR", self.tmp / "sandbox")):
            value.mkdir()
            mock.patch.object(style_registry if name == "EXTRA" else sandbox, name, value).start()
        self.addCleanup(mock.patch.stopall)
        pool = mock.MagicMock()
        pool.connection.return_value = nullcontext(mock.MagicMock())
        self.jobs = []
        app = FastAPI()
        app.include_router(styles_api.router(pool, lambda: None, self.jobs.append, lambda **k: k))
        self.api = TestClient(app)

    def test_file_goes_up_in_chunks_then_becomes_a_draft(self):
        body = {"name": "ref.mp4", "size": 10, "rights": True, "actor": "owner"}
        self.assertEqual(self.api.post("/styles/reference-file", json={**body, "rights": False}).status_code, 422)
        self.assertEqual(self.api.post("/styles/reference-file", json={**body, "name": "ref.exe"}).status_code, 422)
        sid = self.api.post("/styles/reference-file", json=body).json()["style_id"]
        self.assertEqual(self.api.post(f"/styles/reference-file/{sid}/finish").status_code, 409)               # incomplete
        self.assertEqual(self.api.put(f"/styles/reference-file/{sid}?offset=0", content=b"01234").json(), {"offset": 5})
        self.assertEqual(self.api.put(f"/styles/reference-file/{sid}?offset=0", content=b"x").status_code, 409)  # wrong offset
        self.assertEqual(self.api.put(f"/styles/reference-file/{sid}?offset=5", content=b"5678901").status_code, 413)  # too much
        self.api.put(f"/styles/reference-file/{sid}?offset=5", content=b"56789")
        self.assertEqual(self.api.post(f"/styles/reference-file/{sid}/finish").json(), {"style_id": sid})
        self.assertEqual(self.jobs[0]["payload"], {"style_id": sid, "file": True})
        with mock.patch.object(sandbox, "call", lambda folder, n, op: {"analysis": json.loads(json.dumps(ANALYSIS))}):
            with mock.patch("production.db", lambda: nullcontext()), mock.patch("llm.complete", side_effect=llm.BudgetWait("used up")), \
                 self.assertRaises(llm.BudgetWait):
                styles_api.run_reference(self.jobs[0]["payload"])
            self.assertTrue((self.tmp / "sandbox" / sid).exists())   # still needed when the job comes back
            styles_api.run_reference(self.jobs[0]["payload"])
        self.assertEqual([d["id"] for d in styles_api.drafts()], [sid])
        self.assertFalse((self.tmp / "sandbox" / sid).exists())   # the upload is gone, only numbers stay


if __name__ == "__main__":
    unittest.main()
