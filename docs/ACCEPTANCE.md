# Acceptance tests (run 2026-12-11)

    cd worker/mac && ../../.venv/bin/python -m unittest -v test_acceptance

| # | Test | Result |
|---|---|---|
| 1 | One project from script to review, Mac render path | Pass: 16.5 s, 1080x1920, -14.0 LUFS |
| 2 | Mac goes offline mid-render | Pass: VM fallback renderer finished it, in review 154 s after the Mac was killed |
| 3 | Move one count-up | Pass: only animate and render did new work (then QA and playback re-checks); metadata skipped; revert restored the original byte for byte |
| 4 | Style-from-reference dry run on a local clip | Pass: draft and preview written, nothing registered |
| 5 | 10-video batch, dry-run publishing | Pass: 10 in review in 2.2 min, 10 "published" to the dry-run adapter only |

Real: Postgres, the worker API, feeder, job queue and stage code, ffmpeg, Blender, the Mac worker.
Stand-ins on this Mac: the LLM, Wikipedia, Pixabay, the NAS media server, Kokoro and Whisper. The tests prove the
plumbing, not the quality of writing, speech or footage. Videos in the tests are about 20 s, not 60.
