# Acceptance tests (results of 2026-12-11, before rendering moved to emeruth)

    cd worker/mac && ../../.venv/bin/python -m unittest -v test_acceptance

| # | Test | Result |
|---|---|---|
| 1 | One project from script to review | Pass: 16.5 s, 1080x1920, -14.0 LUFS |
| 2 | Mac goes offline mid-render | Removed 2026-12-31: there is no second renderer. A restart resumes instead (`test_worker.KeepsWork`) |
| 3 | Move one count-up | Pass: only animate and render did new work (then QA and playback re-checks); metadata skipped; revert restored the original byte for byte |
| 4 | Style-from-reference dry run on a local clip | Pass: draft and preview written, nothing registered |
| 5 | 10-video batch, dry-run publishing | Pass: 10 in review in 2.2 min, 10 "published" to the dry-run adapter only | (now 2 videos, both drawn by Blender)

Real: Postgres, the worker API, feeder, job queue and stage code, ffmpeg, Blender, the renderer.
Stand-ins: the LLM, Wikipedia, the CLI bridge, the NAS media server, Kokoro and Whisper. The tests prove the
plumbing, not the quality of writing, speech or footage. Videos in the tests are about 20 s, not 60.
