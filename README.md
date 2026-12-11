# Faceless Production House

Self-hosted, multi-channel, CPU-only faceless video production system. Currently in **Phase 1: discovery and architecture**. Nothing is installed on production hosts until the architecture is approved.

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
