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
