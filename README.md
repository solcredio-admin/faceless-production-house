# Faceless Production House

Self-hosted, multi-channel, CPU-only faceless video production system. Phases 1 to 8 are built and running on emeruth (research, scripts, voice, render, review, publishing, analytics, self-healing). Next: [docs/ROADMAP.md](docs/ROADMAP.md) (clipping channels, kids learning channels, live clips, trend data).

## Docs

| Doc | What |
|---|---|
| [docs/ROADMAP.md](docs/ROADMAP.md) | What gets built next and in which order (Phases 10 to 16) |
| [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) | The system as built, pipeline stages, recovery, capacity |
| [docs/NICHE_RESEARCH.md](docs/NICHE_RESEARCH.md) | Channel niches, scoring, candidate new lines |
| [docs/API_INTEGRATIONS.md](docs/API_INTEGRATIONS.md) | YouTube, TikTok, Meta, trend and analytics data sources |
| [docs/INFRASTRUCTURE.md](docs/INFRASTRUCTURE.md), [docs/SECURITY.md](docs/SECURITY.md), [docs/TECH_SELECTION.md](docs/TECH_SELECTION.md) | Hosts, security plan, technology choices |

## What's here now

| Path | What |
|---|---|
| `dashboard/` | Build-progress dashboard (Next.js). Becomes the main management dashboard in Phase 7. |
| `dashboard/data/progress.json` | The single source of build progress. Edit it to update the page. |
| `deploy/compose.yaml` | The compose file used on emeruth (`~/compose/fphouse/`). |
| `.github/workflows/dashboard-image.yml` | Builds `ghcr.io/solcredio-admin/fphouse-dashboard` on every push to `main` that touches `dashboard/`. |
| `.github/workflows/worker-image.yml` | Builds and publishes `ghcr.io/solcredio-admin/fphouse-worker` on every push to `main` that touches the worker or database migrations. |

## Video styles

Each folder in `styles/` is one repeatable look. [backend/worker/style_registry.py](backend/worker/style_registry.py) validates and loads them; the storyboard stage can query it with `find(*tags)` and `load(style_id)` (it does not call it yet).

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

## Mac motion renderer

[worker/mac/motion/](worker/mac/motion/) renders the motion layer (hook words, count-ups, callouts, transitions, camera moves) with headless Blender as a transparent 1080x1920, 30 fps overlay. The pipeline does not call it yet.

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

Behaviour: heartbeat every 20 s; no claiming after 2 minutes without an answer from the VM, or while the staging folder is not mounted; a failed job keeps its local folder in `WORK_DIR`. Encoder: `libx264 -crf 18 -preset slow`, or `RENDER_ENCODER=videotoolbox`, both capped at 8 Mbit/s. A channel picks its look with `strategy.style` (default `vox-explainer`). Music and sound effects are mixed only when a production has `music` or `sfx_cues` artifacts; no pipeline stage creates them yet.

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

Rendered today: scene cuts, footage, word pops, callouts, count-ups, and (Mac renderer only) transitions. SFX, VFX
and music mood are recorded in the storyboard but nothing plays or draws them yet.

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

`settings.render.visuals` is `"blender"` by default (migration 0031); set it to `"stock"` to go back to Pixabay footage.
Blender and stock run side by side: the choice is made once per production at the assets stage (`productions.visuals`,
migration 0032). It is Blender if the Mac switch is on, a Mac renderer was heard from in the last 5 minutes and fewer than
2 Blender videos are waiting for it; otherwise stock. The server renders the stock ones itself, beside the Mac (curated
uploads still wait for the Mac); Blender ones stay queued for the Mac, which never renders on emeruth (no Blender there).
A Blender video replaces stock footage with scenes the Mac draws for every production that has a style. Each style's `look` (style.json) decides how:

| style | look |
|---|---|
| blender-3d | lit 3D sets |
| flat-2d | flat cut-outs with outlines |
| vox-explainer | flat colour with bold bars and a dot grid |
| stick-figure | marker drawings that draw themselves, with a stick presenter |

Subjects (globe, city, coins, rocket, clock, water, mountains, trees, people, gears, light bulb, shield, heart,
computer screen, and three abstract ones) are picked from the words in each scene and the topic title
(`backend/worker/subjects.py`); a scene with no matching word keeps the video's theme, and small props of that theme float through the other
sets. Each video gets its own layout, colour swap, density and camera angle (seeded by the production id). Productions without a style keep using stock footage.
The server never renders Blender scenes: with the Mac off or its dashboard switch off, they wait. Update the Mac
checkout the worker runs from **before** switching it on.

    UPDATE settings SET value = value || '{"visuals": "blender"}' WHERE key='render';

## Overview and roadmap

The read-only Overview page (`/portfolio`) shows totals, uploaded videos with their views and revenue, a Statistics tab with production graphs, and every channel. Channels, accounts and platform keys are set up on the Accounts page. Files are uploaded by dropping them anywhere on the site: a progress bar appears at the lower right and stays until you pick a niche.

Full plan with reasons, data sources, risks and exit criteria: [docs/ROADMAP.md](docs/ROADMAP.md). Order:

| Phase | What | Status |
|---|---|---|
| 1 to 8 | Discovery, foundation, research, content, editing, publishing, analytics, autonomous operation | Built |
| 0 | Close open gates: YouTube API audit, first real reviews, more API quota | Next |
| 10 | Rights registry, trend radar, data connectors (YouTube, Google Trends, GA4, Meta, TikTok Creative Center, Reddit, podcast and Twitch charts) | Planned |
| 11 | Clip engine on our own long-form videos (moment finder, 9:16 reframe, animated captions) | Planned |
| 12 | Kids learning channels: alphabet, phonics, how to read, nursery rhymes, counting (always human review, made for kids) | Planned |
| 13 | Podcast and long-form clipping channels, permitted sources only | Planned |
| 14 | Live stream clips with a fast lane | Planned |
| 15 | TikTok, Instagram and Facebook Reels, plus other languages | Planned |
| 16 | Growth loops: owned audience, digital products, affiliate | Planned |
| 9 | Brand sponsorships: find brands, draft outreach and sponsor reads for approval, track revenue. Starts whenever a channel is sponsor-ready | Planned |

Tasks for every phase are on the Build page (`dashboard/data/progress.json`).
