import os, subprocess, sys, tempfile, unittest
from pathlib import Path

import sfx_library as lib


class Library(unittest.TestCase):
    def test_add_records_license_and_verify_finds_strays(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            nas, manifest = tmp / "nas", tmp / "manifest.json"
            nas.mkdir()
            (tmp / "a.wav").write_bytes(b"RIFFfake")
            os.environ["SFX_LIBRARY_DIR"] = str(nas)
            self.addCleanup(os.environ.pop, "SFX_LIBRARY_DIR", None)
            rel = lib.add(tmp / "a.wav", "punchy-clicks", "pop", "made by the owner", "owned", manifest=manifest)
            self.assertEqual(lib.entries(manifest)[0]["license"], "owned")
            self.assertEqual(lib.verify(manifest), [])
            (nas / "stray.mp3").write_bytes(b"x")
            (nas / rel).write_bytes(b"changed")
            self.assertEqual(len(lib.verify(manifest)), 2)
            for bad in ({"license": "free-i-think"}, {"source": " "}, {"license": "CC-BY-4.0"}, {"pack": "../x"}):
                with self.assertRaises(SystemExit):
                    lib.add(**{"source_file": tmp / "a.wav", "pack": "p", "kind": "pop", "source": "s",
                               "license": "owned", "manifest": manifest, **bad})
            os.environ["SFX_LIBRARY_DIR"] = str(lib.ROOT / "sfx")
            with self.assertRaises(SystemExit):
                lib.library_dir()

    def test_no_audio_is_tracked_under_sfx(self):
        tracked = subprocess.run(["git", "ls-files", "sfx"], cwd=lib.ROOT, capture_output=True, text=True).stdout.split()
        self.assertFalse([t for t in tracked if t.endswith(lib.AUDIO)])


if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).parent))
    unittest.main()
