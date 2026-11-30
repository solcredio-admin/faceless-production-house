# Technology selection

> Refined 2026-11-28 after building everything: see **As built** at the end for what changed and the real production numbers. The benchmark sections below are the original Phase 1 evidence.

## Phase 1 benchmarks (emeruth, 5 vCPU i5-8400)

All numbers are single runs on a shared host. They're good enough to size the system, not to split hairs.

## Local LLM: llama.cpp server + Gemma 3 4B / Qwen3 4B (Q4_K_M)

Task: 150-word Shorts narration with a fixed structure, one prompt, temperature 0.7, 5 threads.

| Model (Q4_K_M) | Wall time | Gen tok/s | Prompt tok/s | RAM | Output quality |
|---|---|---|---|---|---|
| **Gemma 3 4B it** | 52 s (307 tok) | 6.1 | 45 | 3.9 GiB | Best analogy and flow. Ignored "no headings", added timestamps and preamble (strippable by regex). Said data comes from the "hard drive" (should be RAM). |
| **Qwen3 4B Instruct 2507** | 35 s (182 tok) | 5.5 | 48 | 4.6 GiB | Best instruction following (clean narration). Wrong closing claim ("lag means it's using cache"). |
| Llama 3.2 3B | 24 s (166 tok) | 7.5 | 61 | 2.5 GiB | Wordy, weak hook, repetitive. |
| Qwen3 1.7B | 10 s (111 tok) | 11.6 | 104 | 2.0 GiB | Too short, wrong analogy. Fine for classification, not writing. |

**Decision**
- **Writer: Qwen3 4B 2507 and Gemma 3 4B, A/B tested in Phase 4** on 20 prompts per channel. Both fit RAM, and a long-form script (~1,500 words ≈ 2,000 tokens) takes ~6 min.
- **Classifier/tagger: Qwen3 1.7B** (fast) for topic categorization and similarity labels.
- **Every model made a factual error**, so scripts are generated **from a verified fact sheet only** (claims table). A deterministic + LLM script-QA step flags any sentence not traceable to a verified claim, and a human approves every video.
- **Runtime: llama.cpp server** (OpenAI-compatible HTTP, ~100 MB image) over Ollama (bigger image, same engine underneath). One model loaded at a time; the worker swaps models between jobs.
- No AVX-512 on this CPU; AVX2 + FMA is used. Bigger models (7–8B Q4 ≈ 3 tok/s, ~6 GB RAM) are possible for long-form only if Phase 4 A/B shows a clear quality gain.
- A paid model stays **off by default**. The provider abstraction allows switching one task (e.g. long-form script polish) to a paid API after a measured A/B, with cost logged in `ai_usage`.

## TTS: Kokoro (default) + Piper (fallback)

| Engine | 50 s of narration | Real-time factor | Notes |
|---|---|---|---|
| **Kokoro v1.0 ONNX** (fp32 or int8) | 18–20 s | 0.36–0.40 | Natural prosody, many voices (one per channel). int8 is no faster here, but is 88 MB vs 310 MB. |
| **Piper** (lessac-medium) | 1.6 s | 0.04 | Robotic but instant; fallback and draft previews. |

Samples: `benchmarks/voice-kokoro-am_michael.wav`, `benchmarks/voice-piper-lessac.wav` (local only, not in git).

## Subtitles: faster-whisper base.en, int8, word timestamps

| Model | 50 s audio | RTF | Word accuracy vs script |
|---|---|---|---|
| **base.en** | 9.8 s | 0.20 | 146/146 |
| small.en | 11.7 s | 0.24 | 145/146 |

Because we know the script, the subtitle step aligns ASR word timings to the **script text** (we never show ASR spelling errors). base.en is enough.

## Video: FFmpeg (libx264) + Remotion later

- 60 s 1080×1920 at preset veryfast: ~20–40 s with real overlays (synthetic test: 3.2× realtime). Not a bottleneck.
- **Phase 5 starts with FFmpeg + Python-generated overlays** (SVG/PNG via Pillow/cairosvg, ASS subtitles with word highlighting). **Remotion** (headless Chromium, CPU-heavy) is added only for templates that FFmpeg can't do well, after measuring its render time.

## Orchestration and data

| Need | Choice | Why |
|---|---|---|
| Orchestrator | **Existing n8n** on emeruth | Already running; no second instance. Workflows only call the worker API and poll job status. No rendering inside n8n. |
| Database | **New Postgres 17** container for FPHouse | Separate from n8n's SQLite and from other apps' Postgres. |
| Queue | **Postgres `jobs` table with `SELECT … FOR UPDATE SKIP LOCKED`** | One fewer service than Redis; plenty for tens of jobs/day. Redis only if measured contention appears. |
| Workers | **One Python service** (FastAPI API + independent worker pools) | One codebase and image. Script/storyboard, Kokoro TTS/subtitles, and render run in separate single-concurrency pools; the render-only pool is Studio Crew. This lets stages progress across different videos without making the render worker write scripts or generate speech. |
| Dashboard | **Next.js** (the current progress dashboard grows into it) | Already deployed; same repo. |
| Storage | emeruth `/srv/fphouse/work` (scratch), **TrueNAS share** for archive | NAS outage only pauses archiving; active renders never write to the NAS. |
| Notifications | Telegram bot via n8n | Already in the brief; free. |

## Capacity estimate (one Short end-to-end, CPU-only, sequential)

| Step | Time |
|---|---|
| Research + scoring (APIs, Python) | ~1 min |
| Script (4B model) + script QA | ~2 min |
| TTS (Kokoro, 60 s) | ~25 s |
| Subtitles (base.en) | ~12 s |
| Asset fetch + render + media QA | ~2 min |
| **Total** | **~6 min of CPU** |

A long-form 8-minute video is roughly 20–30 min of CPU. **Practical daily capacity while leaving headroom for other services: ~10 Shorts + 3 long-form**, more than the 4-channel experiment needs. The limit is human review time, not compute.

## As built (refined 2026-11-28)

### Decisions that changed

| Phase 1 plan | As built | Why |
|---|---|---|
| A/B Qwen3 4B vs Gemma 3 4B for scripts | **Qwen3 4B** only, plus a persona per channel (style + temperature) | Better instruction following; personas provide variety. A writer A/B is still open (see below). |
| Scenes of ~22 words | **One scene per sentence** | Owner feedback: footage must follow the speech. |
| Generated visuals; stock "later" | **Pixabay clips when their tags match the LLM's footage search**, otherwise a branded card | Owner feedback: visuals must match the context; wrong footage is worse than none. |
| Whisper `base.en` as is | base.en + **1 s silence padding** + dash/apostrophe-aware alignment | Whisper dropped the last words of abrupt audio. |
| Kokoro whole script | **Per sentence**, 0.15 s pauses | Long inputs truncate; the opening felt slow. |
| x264 CRF only | CRF 21 + **8 Mbit/s cap** | Stock footage reached 16 Mbit/s (119 MB per Short). |
| Remotion for motion graphics | **ASS animation layer** in the same FFmpeg pass (word-synced hook, callouts, counters) | Zero extra CPU; no headless Chromium. |
| Redis "if needed" | Not needed | Postgres `SKIP LOCKED` handles hundreds of jobs per hour. |

### Measured in production (last 6 hours of the stress test)

| Stage | Avg | p90 |
|---|---|---|
| Script (fact sheet + LLM + QA) | 96 s | 140 s |
| Render | 40 s | 54 s |
| Voice (Kokoro) | 27 s | 31 s |
| Footage (Pixabay, cached) | 14 s | 18 s |
| Storyboard (incl. LLM footage queries) | 13 s | 21 s |
| Playback check from TrueNAS | 13 s | 21 s |
| Titles | 10 s | 14 s |
| Subtitles | 6 s | 7 s |
| Media QA | 6 s | 8 s |
| Research (per channel) | 6 min | 10 min |

Average finished Short: **13 MB**, 55–60 s. LLM memory peaks at ~6 GiB (cap raised to 7.5 GiB on 2026-11-28 after it hit the old 6 GiB limit).

### Still open

- **Writer A/B** (Qwen3 4B vs Gemma 3 4B) on real fact sheets, judged by your review outcomes: needs ~20 reviewed videos per arm.
- **Music:** no licensed library yet; videos are narration only.
- **Long-form 16:9** format: research and scripts support it; templates are not built.
