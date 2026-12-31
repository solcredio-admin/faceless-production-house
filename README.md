# Faceless Production House

Self-hosted, multi-channel automated edutainment video production studio.

- **Vision:** Produce quality videos with the right trending formula, fully automated.
- **Mission:** Create quality content that is not just entertaining, but genuinely educational.

V1 foundation (Phases 1 to 8) plus the December 2026 studio upgrades (Blender + Agy/Claude scene design, curated upload studio & cut editor, video-quality overhaul, YouTube/TikTok/Instagram adapters, 3D Worker Town) are built and running on emeruth + Mac. Next: [docs/ROADMAP.md](docs/ROADMAP.md) (V2 Phases 0 and 9–14: Trending Formula Engine, Edutainment Craft, Multimodal Autonomous QA, Automated Long-Form + Shorts Funnel, Multi-Platform Learning, Growth Loops).

## Docs

| Doc | What |
|---|---|
| [docs/SYSTEM_ASSESSMENT.md](docs/SYSTEM_ASSESSMENT.md) | 2026-12-17 audit of the built system vs. Vision & Mission (strengths, gaps, immediate wins) |
| [docs/ROADMAP.md](docs/ROADMAP.md) | V2 roadmap aligned to automated edutainment & trending formulas (Phases 0, 9–14) |
| [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) | The system as built, pipeline on emeruth, recovery, retention, capacity |
| [docs/NICHE_RESEARCH.md](docs/NICHE_RESEARCH.md) | Channel lineup (CH01–CH05), niche scoring, V2 edutainment positioning |
| [docs/API_INTEGRATIONS.md](docs/API_INTEGRATIONS.md) | YouTube, TikTok, Instagram, Facebook, trend and analytics data sources |
| [docs/ACCOUNTS.md](docs/ACCOUNTS.md) | Channel handles, `/accounts` OAuth setup, platform audit requirements |
| [docs/CURATED.md](docs/CURATED.md) | Curated video/script uploads, sandboxed ingest, cut editor & review tools |
| [docs/WORLD.md](docs/WORLD.md) | 3D voxel Worker Town landing page (`/`) |
| [docs/SECURITY.md](docs/SECURITY.md), [docs/TECH_SELECTION.md](docs/TECH_SELECTION.md), [docs/ACCEPTANCE.md](docs/ACCEPTANCE.md) | Security plan, technology choices, acceptance tests |

## What's here now

| Path | What |
|---|---|
| `dashboard/` | Studio web app (Next.js): 3D Worker Town (`/`), Review & Cut Editor (`/review`), Overview & Stats (`/portfolio`), Topics (`/topics`), Styles (`/styles`), Accounts (`/accounts`), Build Progress (`/build`). |
| `dashboard/data/progress.json` | Source of build progress shown on `/build`. |
| `backend/worker/` | FastAPI worker API, Postgres job queue, feeder, research, script/QA, long-form episodes (`longform.py`, `clips.py`, `packaging.py`), TTS/subtitles, sound, FFmpeg render, curated stages, review bot, publishing adapters, analytics & bandit. |
| `worker/mac/` | The renderer: Agy- or Claude-designed Blender 3D scenes (`scene_design.py`), chunked 16:9 chapter rendering (`chapters.py`), 4 visual looks, motion overlays, curated storyboards. |
| `styles/` | Registered visual styles (`blender-3d`, `flat-2d`, `vox-explainer`, `stick-figure`) and schema. |
| `deploy/compose.yaml` | The compose file used on emeruth (`~/compose/fphouse/`). |
| `.github/workflows/dashboard-image.yml` | Builds `ghcr.io/solcredio-admin/fphouse-dashboard` on every push to `main` that touches `dashboard/`. |
| `.github/workflows/worker-image.yml` | Builds and publishes `ghcr.io/solcredio-admin/fphouse-worker` on every push to `main` that touches the worker or database migrations. |

## Video styles

Each folder in `styles/` is one repeatable look. [backend/worker/style_registry.py](backend/worker/style_registry.py) validates and loads them; channels assign a default style in `strategy.style` (or compete across styles when `settings.content.style_arms` is on). You can also generate draft styles from a reference video URL or uploaded clip (<=150 s) on the `/styles` page (analyzed inside the isolated `sandbox` container; reference media is deleted after numbers are extracted).

Render a style's short example (needs ffmpeg; `blender-3d` also needs Blender, or set `BLENDER=/path/to/blender`):

```bash
.venv/bin/python backend/worker/style_registry.py flat-2d /tmp/flat-2d.mp4
```

### Add a style by hand

1. Copy the closest folder to `styles/<style-id>/` (lowercase words joined by hyphens).
2. Edit `style.json`. Set `id` to the folder name. Every field is required and checked against `styles/schema.json`. Fonts are limited to the ones the worker image installs (Anton, DejaVu Sans); to add one, install an openly licensed font in `backend/worker/Dockerfile` and add its name to the schema.
3. Put the motion code in `motion/` and point `style.json` `motion` at its entry file:
   - `*.txt` is an ffmpeg filter graph that ends in `[v]`. `.ass` files next to it are copied beside it.
   - `*.py` is a Blender script. It receives `-- <style.json> <out_dir>` and writes `0001.png`, `0002.png`, ... at 30 fps.
   - In `.txt` and `.ass` files, `${bg}`, `${text}`, `${accent}`, `${secondary}` are palette colours, `${accent_ass}` (and so on) the ASS form, and `${font_display}`, `${font_body}` the fonts. Write a literal dollar sign as `$$`.
4. Write `SKILL.md`: when to use the style, how to apply it, what a reviewer checks.
5. Keep `reference/` to written notes (`.md`). Never add copied footage, music, logos or fonts.
6. Add `{"id": "<style-id>", "tags": [...]}` to `styles/registry.json`.
7. Render the example, watch it, then run the checks:

```bash
cd backend/worker && ../../.venv/bin/python -m unittest test_style_registry
```

No em or en dashes in any file under `styles/`; the checks enforce it. `render_engine` only affects Blender motion. `sfx_pack` is a name for now: no sound packs exist yet.

## Motion and scene renderer

[worker/mac/motion/](worker/mac/motion/) draws every video (the folder keeps its old name; it runs on emeruth): the 3D scenes with headless Blender (Cycles on the CPU, designed per scene by `worker/mac/scene_design.py`) and the text layer (hook words, count-ups, callouts, transitions) with Pillow (`text_layer.py`), at 1080x1920 (Shorts) or 1920x1080 (episodes), 30 fps. Scenes are drawn "on twos": every second frame is rendered and shown twice.

```bash
.venv/bin/python backend/worker/motion_plan.py vox-explainer storyboard.json words.json 58.9 plan.json
```

```bash
.venv/bin/python worker/mac/motion/render_motion.py plan.json out/ --mov
```

```bash
.venv/bin/python worker/mac/motion/benchmark.py
```

- Blender is pinned in `worker/mac/motion/config.json` and `worker/mac/Dockerfile`; any other version is refused. `backdrop` in config.json sets samples and size: 6 samples at 67% with the fast denoiser looks the same as full quality and takes 3 to 9 seconds a frame on emeruth.
- Fonts come only from `fonts/` (or `FPHOUSE_FONTS_DIR`, a folder with the same `fonts.json`). Each entry needs a license file and a checksum.
- Output: `frames/00001.png` onward, or `motion.mov` (ProRes 4444) with `--mov`, plus `manifest.json` listing every frame.

## Renderer service

The compose service `renderer` runs [worker/mac/render_worker.py](worker/mac/render_worker.py) on emeruth (image `fphouse-renderer`: the worker image plus Blender). It claims `render` and `curated_storyboard` jobs from the worker's `/remote` API, asks Agy or Claude for the scene designs through the CLI bridge, draws, mixes the sound with ffmpeg and uploads the MP4, where media QA and the rest of the pipeline continue. No other machine takes part.

- A Short takes one to three hours. Its design and finished frames are kept in `/home/don/fphouse-data/render/drawn` for 3 days, so a restart, an update or a new sound mix goes on from there.
- When the subscriptions are used up, or the "Subs" switch in the site header is off, jobs wait without losing an attempt and go on by themselves.
- The script is reviewed before drawing (`review_bot.before_drawing`), so weak scripts are rewritten before they cost hours.
- Encoder: `libx264 -crf 18 -preset slow`, capped at 8 Mbit/s. Music and sound effects are prepared by `backend/worker/sound.py`.
- The local LLM (`llm`) is not started: `docker compose --profile local-llm up -d llm` brings it back.

The end-to-end test runs a 20 second sample through a throwaway Postgres, the real API, the worker and the VM's media QA (needs `postgresql@17`, uvicorn and Blender; a few minutes):

```bash
cd worker/mac && ../../.venv/bin/python -m unittest test_worker test_e2e
```

## Run locally

```bash
cd dashboard && npm install && npm run dev   # http://localhost:3022
npm test                                     # validates progress.json
```

## Deploy (emeruth)

Live at https://fphouse.ts.solcredio.net (Tailscale only, Traefik `tailnet-only` middleware).

```bash
ssh emeruth 'cd ~/compose/fphouse && docker compose pull && docker compose up -d'
```

The dashboard and worker images are published to GHCR. The worker image is built from the repository root so its database migrations are included.

## Structured scripts and Claude

`backend/worker/script_revision.py` writes the script as hook, turn, problem, solution and close, and returns the
fact-sheet line behind each claim (stored on the script artifact). It is off by default (migration 0025). Switch in
`settings.content`:

```sql
UPDATE settings SET value = value || '{"script_revision": true}' WHERE key='content';  -- use the structure
```

Every text comes from the Agy and Claude subscriptions through the bridge (`CLI_BRIDGE_URL`); when they are used up, work
waits (`llm.BudgetWait`). `"script_llm": "claude"` (paid, `ANTHROPIC_API_KEY`) only counts without a bridge. Compare the two on three test topics with `scripts/compare_scripts.py`; results are in
`docs/SCRIPT_REVISION_TEST.md`.

## Edit decisions

With `edit_decisions` on, the assets stage asks an LLM to cut the recorded narration into scenes and cues
(`backend/worker/edit_decisions.py`, prompt `prompts/storyboard.md`, contract `schemas/storyboard.schema.json`).
Invalid replies are retried twice and every call is logged in `ai_usage`. Scenes with no honest footage get a moving
background in the channel's colours. Off by default; needs `ANTHROPIC_API_KEY`:

```sql
UPDATE settings SET value = value || '{"edit_decisions": true}' WHERE key='content';
```

Rendered today: Blender scenes, word pops, callouts, count-ups, transitions, ducked mood-matched or smooth synthesized music beds, and licensed (`sfx/manifest.json` / `SFX_LIBRARY_DIR`) or synthesized SFX (`sfx_hit`, `sfx_whoosh`, `sfx_pop` synced to reveals).

## Commands (bin/fph)

- `bin/fph revise <project> "<instruction>"` shows a plan and asks before running (`--yes` skips the question).
  "move the count-up to 12.4s" and "remove the callout 'x'" are applied without Claude. Unchanged stages are skipped.
  `bin/fph versions <project>` lists versions, `bin/fph revert <project> <n>` goes back. Needs `WORKER_URL` and
  `WORKER_TOKEN` in `worker/mac/.env`. With no `ANTHROPIC_API_KEY`, Claude runs through your Claude Code login.
- `bin/fph style-from-reference <file>` (or `<url> --i-have-rights`) writes a draft style; the media is not kept.
  Register it with `bin/fph style-approve <id> --tags ...`.
- `bin/fph sfx-add <file> --pack p --kind whoosh --source URL --license CC0-1.0` copies a licensed sound to
  `SFX_LIBRARY_DIR` on the NAS and records it in `sfx/manifest.json`; `bin/fph sfx-verify` checks the two match.
  Audio is never committed. Renders do not use the library yet.

Style trends: `styles/<id>/trends.md`. A monthly Claude scheduled task writes proposals to `docs/trend-proposals/`.

## Blender-only visuals

There is no stock footage: Blender draws every video. Each channel has its own presenter, world and style (`worker/mac/motion/casts.py`, `strategy.style`):

| style | look |
|---|---|
| blender-3d | CH01: a workshop robot in a neon-blue maker lab, the topic on a projector pad |
| flat-2d | CH02: a papercraft analyst in a green and gold card city, the topic on giant coins |
| stick-figure | CH03: a glowing stick-figure astronaut on an observatory deck, the topic floating in gyroscope rings |
| vox-explainer | CH04: an archivist in a candlelit map room, the topic as a model on the table |
| soft-clay | CH05: a clay thinker with a visible brain, the topic in a thought cloud |
| dialogue-3d | CH06: the Host and Agy talking in an animated night room, the topic as a hologram between them |

The presenters and worlds are in `worker/mac/motion/casts.py`. All looks are drawn with Cycles on the CPU, every second frame (15 drawn frames per second); an interrupted render continues with the frames it already has.

Every picture is designed from the script: before rendering, the renderer asks Antigravity (`agy -p`, first the Gemini quota, then its Claude quota) and then Claude (`claude -p`) when agy's 5-hour limit or this week's share is used up (`LLM_CLI_ORDER`, see `scripts/claude_cli.py`). The reply is clamped data, never code. Mouths and gestures follow the real spoken word timings (`speech_spans`).

## Overview and V2 roadmap

The landing page (`/`) shows the 3D Worker Town ([docs/WORLD.md](docs/WORLD.md)). The read-only Overview page (`/portfolio`) shows totals, uploaded videos with views and revenue, a Statistics tab with production graphs, and every channel. Channels, accounts, and platform keys (YouTube, TikTok, Instagram) are managed on `/accounts`, and reference-based styles on `/styles`. Files are uploaded by dropping them anywhere on the site: a progress bar appears at the lower right and stays until you pick a niche.

Full system audit in [docs/SYSTEM_ASSESSMENT.md](docs/SYSTEM_ASSESSMENT.md) and full V2 roadmap in [docs/ROADMAP.md](docs/ROADMAP.md). Order:

| Phase | What | Status |
|---|---|---|
| **1 to 8** | V1 Foundation: discovery, queue, research, content, rendering, publishing, analytics, autonomous ops + Dec 2026 Mac Blender, curated studio, multi-platform adapters | Built |
| **0** | Unblock & activate built quality: YouTube API audit, verify CH01–CH05, enable `script_revision` / `style_arms`, add licensed music & SFX library | Next |
| **9** | Trending Formula Engine: multi-signal Trend Radar, educational outlier & formula extractor, versioned `formulas` registry in the bandit | Planned |
| **10** | Edutainment Craft Upgrade: dual entertainment+educational QA, TTS speech normalization, data-driven Blender visuals (charts/timelines/scales), mood-matched licensed audio | Planned |
| **11** | Multimodal Autonomous QA & Self-Correction: frame + audio inspection for review bot, targeted single-stage auto-revision, graduated autonomy tiers with circuit-breakers | Planned |
| **12** | Automated Long-Form (16:9, 5–10 min) & Own-Content Shorts Funnel (3–6 funnel Shorts per episode, zero rights risk) | Planned |
| **13** | Multi-Platform Distribution & Cross-Platform Formula Learning (TikTok, Instagram Reels, Facebook Reels, cross-platform analytics, evergreen localization) | Planned |
| **14** | Compounding Growth Loops, Educational Assets & Brand Sponsorships (series/playlists, viewer-question loop, study guides/site with GA4/GSC, sponsorships) | Planned |

*Deferred tracks (evaluated, outside core V2):* Kids learning channels (Phase 15+ once core edutainment is profitable), third-party podcast clipping, and live-stream clipping.

*(Note: `dashboard/data/progress.json` still reflects the pre-2026-12-17 roadmap and can be synced in the next dashboard code update.)*
