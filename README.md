# Faceless Production House

Self-hosted, multi-channel automated edutainment video production studio.

- **Vision:** Produce quality videos with the right trending formula, fully automated.
- **Mission:** Create quality content that is not just entertaining, but genuinely educational.

V1 foundation (Phases 1 to 8) plus the December 2026 studio upgrades (Mac Blender + Claude scene design, curated upload studio & cut editor, video-quality overhaul, YouTube/TikTok/Instagram adapters, 3D Worker Town) are built and running on emeruth + Mac. Next: [docs/ROADMAP.md](docs/ROADMAP.md) (V2 Phases 0 and 9–14: Trending Formula Engine, Edutainment Craft, Multimodal Autonomous QA, Automated Long-Form + Shorts Funnel, Multi-Platform Learning, Growth Loops).

## Docs

| Doc | What |
|---|---|
| [docs/SYSTEM_ASSESSMENT.md](docs/SYSTEM_ASSESSMENT.md) | 2026-12-17 audit of the built system vs. Vision & Mission (strengths, gaps, immediate wins) |
| [docs/ROADMAP.md](docs/ROADMAP.md) | V2 roadmap aligned to automated edutainment & trending formulas (Phases 0, 9–14) |
| [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) | The system as built, hybrid Mac+emeruth pipeline, recovery, retention, capacity |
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
| `worker/mac/` | Mac render worker: Claude-designed Blender 3D scenes (`scene_design.py`), chunked 16:9 chapter rendering (`chapters.py`), 4 visual looks, motion overlays, curated storyboards. |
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

## Mac motion & scene renderer

[worker/mac/motion/](worker/mac/motion/) renders both full Blender 3D scenes (designed per scene from the script via `worker/mac/scene_design.py`) and the motion overlay layer (hook words, count-ups, callouts, transitions, camera moves) with headless Blender at 1080x1920 (Shorts) or 1920x1080 (episodes), 30 fps. The Mac render worker (`worker/mac/render_worker.py`) runs this automatically for Blender-assigned productions.

```bash
.venv/bin/python backend/worker/motion_plan.py vox-explainer storyboard.json words.json 58.9 plan.json
```

```bash
.venv/bin/python worker/mac/motion/render_motion.py plan.json out/ --mov
```

```bash
.venv/bin/python worker/mac/motion/benchmark.py
```

- Blender is pinned in `worker/mac/motion/config.json`; any other version is refused. After upgrading Blender, rerun the benchmark and change the pin.
- Fonts come only from `fonts/` (or `FPHOUSE_FONTS_DIR`, a folder with the same `fonts.json`). Each entry needs a license file and a checksum.
- Output: `frames/00001.png` onward, or `motion.mov` (ProRes 4444) with `--mov`, plus `manifest.json` listing every frame.

## Mac render worker

[worker/mac/](worker/mac/) renders `render` jobs on the Mac: it claims them from the VM worker API over the tailnet, draws the Blender motion layer, composites with ffmpeg, copies the MP4 to a NAS staging folder, verifies it, and uploads it to the VM, where media QA and the rest of the pipeline continue unchanged.

Set up, in this order:

1. Deploy a worker image that has the `/remote` endpoints.
2. Mount a NAS staging folder on the Mac. Nothing cleans it up yet.
3. Copy `worker/mac/.env.example` to `worker/mac/.env`, fill it in and `chmod 600` it. The Mac needs ffmpeg, the pinned Blender and `.venv` with the worker's `psycopg`.
4. Try one poll by hand, then install the launchd agent (it runs under `caffeinate`; log in `~/Library/Logs/fphouse-render.log`):

```bash
.venv/bin/python worker/mac/render_worker.py --once
```

```bash
.venv/bin/python worker/mac/install_agent.py install
```

5. Use the "Mac" switch in the site header (on by default). Off disconnects the Mac and emeruth does everything itself.

Behaviour: heartbeat every 20 s; no claiming after 2 minutes without an answer from the VM, or while the staging folder is not mounted; a failed job keeps its local folder in `WORK_DIR`. Encoder: `libx264 -crf 18 -preset slow`, or `RENDER_ENCODER=videotoolbox`, both capped at 8 Mbit/s. A channel picks its look with `strategy.style` (default `vox-explainer`). Music and sound effects are prepared by `backend/worker/sound.py` (licensed tracks from `/work/library/music` or a synthesized chord bed fallback, plus synthesized SFX cues) and mixed by both the Mac and VM renderers.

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
UPDATE settings SET value = value || '{"script_llm": "claude"}'  WHERE key='content';  -- Claude instead of local
```

Claude is paid and needs `ANTHROPIC_API_KEY` in the deploy `.env`; `"script_llm": "writer"` goes back to the local
model. Compare the two on three test topics with `scripts/compare_scripts.py`; results are in
`docs/SCRIPT_REVISION_TEST.md`.

## Edit decisions

With `edit_decisions` on, the assets stage asks an LLM to cut the recorded narration into scenes and cues
(`backend/worker/edit_decisions.py`, prompt `prompts/storyboard.md`, contract `schemas/storyboard.schema.json`).
Invalid replies are retried twice and every call is logged in `ai_usage`. Scenes with no honest footage get a moving
background in the channel's colours. Off by default; needs `ANTHROPIC_API_KEY`:

```sql
UPDATE settings SET value = value || '{"edit_decisions": true}' WHERE key='content';
```

Rendered today: scene cuts, footage/Blender scenes, word pops, callouts, count-ups, transitions (Mac renderer), ducked mood-matched or smooth synthesized music beds, and licensed (`sfx/manifest.json` / `SFX_LIBRARY_DIR`) or synthesized SFX (`sfx_hit`, `sfx_whoosh`, `sfx_pop` synced to reveals).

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

## Styles as bandit arms, and the render fallback

`settings.content.style_arms` (off) lets every registered style compete per channel; Portfolio shows a score per style.
Only turn it on with the Mac renderer: the VM renderer draws no styles and credits none.
With the "Mac" switch on, a render waiting `REMOTE_FALLBACK_MIN` (15) minutes with no Mac heard from is rendered
on the VM. Scheduling, the queue, publishing, analytics, watchdog, backups, NAS housekeeping and the bandit stay on
the VM and use no Claude. Acceptance tests: `docs/ACCEPTANCE.md`.

## Blender-only visuals

Ask Agy (CH06) Shorts are always Blender: they wait for the Mac and never fall back to stock. While the Mac is off the channel stops at its
in-flight limit, so old AI news does not pile up. The CLI writes a beat storyboard for them (`DIALOGUE_SYSTEM` in `worker/mac/scene_design.py`).

`settings.render.visuals` is `"blender"` by default (migration 0031); set it to `"stock"` to go back to Pixabay footage.
Blender and stock run side by side: the choice is made once per production at the assets stage (`productions.visuals`,
migration 0032). It is Blender if the Mac switch is on, a Mac renderer was heard from in the last 5 minutes and fewer than
2 Blender videos are waiting for it; otherwise stock. The server renders the stock ones itself, beside the Mac (curated
uploads still wait for the Mac); Blender ones stay queued for the Mac, which never renders on emeruth (no Blender there).
A Blender video replaces stock footage with scenes the Mac draws for every production that has a style. Each style's `look` (style.json) decides how:

| style | look |
|---|---|
| blender-3d | lit 3D scenes built from the topic, no characters |
| dialogue-3d | the Host and Agy talking in an animated night room, the topic as a hologram between them (CH06) |
| flat-2d | flat cut-outs with outlines |
| vox-explainer | flat colour with bold bars and a dot grid |
| stick-figure | marker drawings that draw themselves, with a stick presenter |

Every picture is designed from the script: before rendering, the Mac worker asks Claude Pro (`claude -p`, automatically failing over to Antigravity `agy -p` with a cooldown window when Claude hits a usage/rate limit, or balancing both via `LLM_CLI_ORDER=roundrobin`) to direct each scene's talking-head speaker/shot/emotion and custom primitive topic props (`worker/mac/scene_design.py`). The reply is clamped data, never code. Character mouths and gestures sync to real spoken word timings (`speech_spans`). A revised Blender video never falls back to stock footage: with the Mac off it stays queued until the Mac is back.

    UPDATE settings SET value = value || '{"visuals": "blender"}' WHERE key='render';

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
