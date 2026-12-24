# Security plan

## Network exposure

| Service | Exposure |
|---|---|
| FPHouse dashboard / approval center | Public through averion's Caddy, password sign-in required: `fphouse.solcredio.net` (full dashboard, admins included) and `review.solcredio.net` (review pages only). Also `fphouse.ts.solcredio.net` over Tailscale. |
| Worker API, Postgres, llama.cpp, TTS, ASR | Bound to `127.0.0.1` or a private Docker network on emeruth. No Traefik route. |
| n8n | Unchanged (already public at n8n.solcredio.net). FPHouse webhooks into n8n use a shared-secret header and are only called from the tailnet. |
| Telegram notifications | Outbound only. Approval links point at the tailnet-only dashboard, so a leaked link is useless off-tailnet. |

## Secrets

- No secrets in git or in the Obsidian vault. `.env` is gitignored, and services ship `.env.example` templates.
- Platform app keys (`/secrets/apps/<platform>.json`) and per-account OAuth refresh tokens (`/secrets/<credential_ref>.json`) live on emeruth in `~/compose/fphouse/secrets/` (`chmod 600` files inside `chmod 700` dir), managed via the admin-only `/accounts` page. Postgres stores only `credential_ref` names, never tokens or client secrets.
- Server `.env` files: `chmod 600`, owner `don`.
- Dashboard sessions use signed cookies backed by password auth (admin and reviewer roles; 5 failed tries lock a username for 15 minutes).

## Least privilege

- YouTube OAuth scopes: `youtube.upload` plus `youtube.readonly` for publishing, `yt-analytics.readonly` for analytics. No full `youtube` scope.
- One Google Cloud project and one OAuth client for all channels, with one token per channel (brand account).
- Containers: `read_only`, `cap_drop: ALL`, `no-new-privileges`, memory limits, non-root user.

## Integrity rules

- Approval rows store the sha256 of the exact render and metadata. The scheduler refuses to publish when the hashes differ.
- The feedback-guided review bot is enabled by default (migration 0023); only an admin can disable it. Bot decisions are recorded separately from human training feedback, and uncertain reviews fail closed. Confident bot approvals enter the publishing schedule (YouTube defaults public unless an account privacy override is set, subject to Google's API audit lock). Curated uploads always require human review.
- `publications` has a unique `(production, account)` constraint, so a duplicate upload is impossible at the database level.
- The `events` table is append-only (no UPDATE/DELETE grants for the app role).
- Claude scene designs (`worker/mac/scene_design.py`) return strictly schema-validated, clamped primitive data only — never executable code.

## Backups

- Postgres: nightly `pg_dump` to TrueNAS, keep 14 daily and 8 weekly. A restore test is part of Phase 2 done-criteria.
- n8n workflows: exported as JSON into `n8n/workflows/` in git (no credentials). n8n credentials are backed up encrypted with the existing n8n data directory.
- Media: projects archived to TrueNAS after QA and approval. The local copy is deleted only after the NAS sha256 matches.

## Rate limiting and webhooks

- Worker API: token auth (`Authorization: Bearer`), plus Traefik rate-limit middleware if it is ever routed.
- n8n webhook nodes: header auth.

## As built (updated 2026-12-17)

- **Browser-facing:** only the dashboard (public through averion Caddy with password sign-in at `fphouse.solcredio.net` and review-only `review.solcredio.net`, plus `127.0.0.1:3022` behind Traefik with `tailnet-only`) and the media server (`127.0.0.1:3024`, tailnet only; public visitors stream video through the dashboard's signed-in proxy). The worker API is never public. No two-factor sign-in yet: use long passwords; 5 failed tries lock a username for 15 minutes.
- **Worker API & Mac renderer:** bound to emeruth's tailnet address only, bearer token compared in constant time. The dashboard calls it server-side so the token never reaches browsers. The Mac worker authenticates over Tailscale using `WORKER_TOKEN` (`worker/mac/.env`, `chmod 600`) and verifies sha256 on every downloaded input and NAS upload.
- **Untrusted media sandbox:** `sandbox` container (`network_mode: none`, read-only root, `cap_drop: ALL`, `no-new-privileges`, 2 GB RAM, `pids_limit: 200`) isolates all ffprobe/ffmpeg decoding for curated video uploads and style-from-reference analysis. Reference videos are deleted immediately after numeric metrics are extracted.
- **Second-source redirect guard:** `TrustedRedirects` in `production.py` blocks redirects to untrusted or internal hosts before requesting them (SSRF protection).
- **Media server:** nginx-unprivileged, read-only root and NAS mount, regex allowlist (`P-YYYY-MM-NNNN/(renders|subtitles|assets)/*.mp4|vtt|png`); everything else returns 404, and traversal was tested.
- **Containers:** read-only root filesystems, `cap_drop: ALL`, `no-new-privileges`, memory caps; the worker's `/tmp` allows exec only because Kokoro's espeak loader needs it.
- **Secrets:** emeruth `~/compose/fphouse/.env` (`chmod 600`) holds DB, worker, Telegram, n8n, Pixabay, and optional API secrets; platform app keys and per-account OAuth tokens (YouTube, TikTok, Instagram) live in `secrets/` (`chmod 700`, files `chmod 600`), written via `/accounts`. Never in git (`.gitignore` covers `.env*`, `secrets/`, `.n8n-state.json`) and never in the Obsidian vault.
- **Integrity:** approvals store the sha256 of the exact render and metadata; the publisher refuses changed files. `publications` is unique per `(production, account)`.
- **Automated review:** enabled by default (`review_bot`, migration 0023), admin-toggleable. Cannot inspect video frames or audio yet; fails closed on missing QA or unverifiable visual/voice claims. Phase 11 adds multimodal frame/audio QA with retention circuit-breakers. A breaker pause ends by itself after 24 hours and approves what the bot passed meanwhile; only a platform strike waits for a manual reset.
- **Telegram:** outbound only; the bot token is never logged (errors log the exception type only).
- **Public repo caveat:** the repo is public, so `docs/INFRASTRUCTURE.md` (internal IPs and host roles) is kept out of git.
