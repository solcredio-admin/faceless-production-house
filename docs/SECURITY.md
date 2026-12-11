# Security plan

## Network exposure

| Service | Exposure |
|---|---|
| FPHouse dashboard / approval center | Public through averion's Caddy, password sign-in required: `fphouse.solcredio.net` (full dashboard, admins included) and `review.solcredio.net` (review pages only). Also `fphouse.ts.solcredio.net` over Tailscale. |
| Worker API, Postgres, llama.cpp, TTS, ASR | Bound to `127.0.0.1` or a private Docker network on emeruth. No Traefik route. |
| n8n | Unchanged (already public at n8n.solcredio.net). FPHouse webhooks into n8n use a shared-secret header and are only called from the tailnet. |
| Telegram notifications | Outbound only. Approval links point at the tailnet-only dashboard, so a leaked link is useless off-tailnet. |

## Secrets

- No secrets in git. `.env` is gitignored, and every service ships an `.env.example`.
- Platform OAuth tokens (YouTube, later TikTok/Meta) live in **n8n credentials** (encrypted with n8n's key). Postgres stores only `credential_ref` names.
- Server `.env` files: `chmod 600`, owner `don`.
- The dashboard login (Phase 7) gets its own password/session secret in `.env`; until then the dashboard is read-only and tailnet-only.

## Least privilege

- YouTube OAuth scopes: `youtube.upload` plus `youtube.readonly` for publishing, `yt-analytics.readonly` for analytics. No full `youtube` scope.
- One Google Cloud project and one OAuth client for all channels, with one token per channel (brand account).
- Containers: `read_only`, `cap_drop: ALL`, `no-new-privileges`, memory limits, non-root user.

## Integrity rules

- Approval rows store the sha256 of the exact render and metadata. The scheduler refuses to publish when the hashes differ.
- The feedback-guided review bot is enabled by default; only an admin on the private dashboard host can disable it. Bot decisions are recorded separately from human training feedback, and uncertain reviews remain in the human queue. Confident approvals enter the configured upload schedule; YouTube defaults to private.
- `publications` has a unique (production, account) constraint, so a duplicate upload is impossible at the database level.
- The `events` table is append-only (no UPDATE/DELETE grants for the app role).

## Backups

- Postgres: nightly `pg_dump` to TrueNAS, keep 14 daily and 8 weekly. A restore test is part of Phase 2 done-criteria.
- n8n workflows: exported as JSON into `n8n/workflows/` in git (no credentials). n8n credentials are backed up encrypted with the existing n8n data directory.
- Media: projects archived to TrueNAS after QA and approval. The local copy is deleted only after the NAS sha256 matches.

## Rate limiting and webhooks

- Worker API: token auth (`Authorization: Bearer`), plus Traefik rate-limit middleware if it is ever routed.
- n8n webhook nodes: header auth.

## As built (refined 2026-11-28)

- **Browser-facing:** only the dashboard (public through Caddy, and `127.0.0.1:3022` behind Traefik with `tailnet-only`) and the media server (`127.0.0.1:3024`, tailnet only; public visitors get video through the dashboard's signed-in proxy). The worker API is never public. No two-factor sign-in yet: use long passwords; 5 failed tries lock a username for 15 minutes.
- **Worker API:** bound to emeruth's tailnet address only, bearer token compared in constant time. The dashboard calls it server-side, so the token never reaches the browser.
- **Media server:** nginx-unprivileged, read-only root and NAS mount, regex allowlist (`P-YYYY-MM-NNNN/(renders|subtitles|assets)/*.mp4|vtt|png`); everything else returns 404, and traversal was tested.
- **Containers:** read-only root filesystems, `cap_drop: ALL`, `no-new-privileges`, memory caps; the worker's `/tmp` allows exec only because Kokoro's espeak loader needs it.
- **Secrets:** emeruth `~/compose/fphouse/.env` (chmod 600) holds DB, worker, Telegram, n8n API, Pixabay and (later) YouTube client secrets; per-channel YouTube refresh tokens go in `secrets/` (chmod 700, mounted read-only). Never in git (`.gitignore` covers `.env*`, `secrets/`, `.n8n-state.json`) and never in the vault.
- **Integrity:** approvals store the sha256 of the exact render and metadata; the publisher refuses changed files. `publications` is unique per (production, account).
- **Automated review:** the bot is opt-in and its toggle is admin-only on the private host. It cannot inspect video frames; uncertain visual judgments are left for a human.
- **Telegram:** outbound only; the bot token is never logged (errors log the exception type only).
- **Public repo caveat:** the repo is public, so `docs/INFRASTRUCTURE.md` (internal IPs and host roles) is kept out of git.
