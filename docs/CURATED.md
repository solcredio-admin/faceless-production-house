# Curated uploads and niches

Your own video (.mp4, .mov, up to 10 minutes and 1 GB) becomes a 1920x1080 long-form video; a script (.txt) becomes a
9:16 short. An upload that is not 16:9 gets black bars, never a crop. It always goes to human review, never to the review bot.

## Flow

Upload page (8 MB chunks, resumable, sha256 checked) or a file copied into `curated/inbox/` on the NAS
-> Inbox -> pick a niche -> file moves to `curated/<niche-slug>/<upload-id>/` -> production.

- Video: ingest -> transcribe -> detect -> storyboard (Claude, on the Mac) -> assets -> render -> video_qa -> metadata -> review.
- Script: the normal storyboard/voice/footage pipeline; no LLM script step, no fact check, labelled human-supplied.
- "Mac" switch (site header, on by default): off disconnects the Mac completely and emeruth does everything.
  Your own videos then get a rule-based edit (retakes and pauses cut, words unchanged) and plain text instead of Blender.
- Claude gets text and timings only. It answers with word indexes, so it cannot add or rewrite words.
- Nothing under `curated/` is overwritten or deleted by FPHouse.
- `niches` and `niche_accounts` are database views over `channels` and `platform_accounts`, so CH01 to CH04 keep their settings.
- Captions are ASS (libass). When the Mac renders (the "Mac" switch in the site header), the style's Blender layer draws the hook,
  count-ups, callouts and transitions over the speaker. The server's fallback renderer draws them as plain ASS text.
- No style here has a HyperFrames engine.

## Safety

ffprobe/ffmpeg read the upload only inside the `sandbox` service: no network, read-only root, no capabilities,
2 GB memory, timeouts, one shared scratch folder. Upload and niche pages are admin-only and tailnet-only.

## Deploy (each step needs the owner's OK)

1. NAS: create `FPHouse/curated/inbox`, writable by uid 1000. On emeruth, create `/home/don/fphouse-nas/curated` and mount
   that NAS folder there from `/etc/fstab` (needs sudo; `nofail` keeps boot and the worker independent of the NAS):
   `10.10.1.29:/mnt/solcredio/FPHouse/curated /home/don/fphouse-nas/curated nfs4 rw,soft,timeo=100,retrans=3,nofail,_netdev,x-systemd.automount 0 0`
   While it is not mounted, uploads answer 503 and the rest of the studio keeps running.
2. emeruth: `mkdir -p /home/don/fphouse-data/work/sandbox` as `don` before `docker compose up` (Docker would create it as root).
3. Build and push the images, update `compose.yaml` and `archiver.sh`, `docker compose up -d`. Migration `0028_curated.sql`
   runs at worker start; take a database backup first.
4. The first transcription downloads the faster-whisper `base` model (about 150 MB) into `/models/hf`.
5. Mac worker (required for the storyboard step): mount the FPHouse staging share, create `worker/mac/.env`, run
   `worker/mac/install_agent.py`, and check `claude` is signed in. Use the "Mac" switch in the site header to let
   the Mac render, and turn it off when you need the computer.
6. Traefik body limit, below.

## Traefik diff (not applied)

`emeruth:~/compose/traefik/dynamic/routes.yml`. Only the upload route gets a limit (9 MiB: one 8 MiB chunk).

```diff
   routers:
     fphouse:                     # Faceless Production House build dashboard (tailnet only)
       rule: Host(`fphouse.ts.solcredio.net`)
       entryPoints: [websecure]
       middlewares: [tailnet-only]
       service: fphouse
+    fphouse-upload:              # curated uploads: same app, request body capped
+      rule: Host(`fphouse.ts.solcredio.net`) && PathPrefix(`/api/uploads`)
+      entryPoints: [websecure]
+      middlewares: [tailnet-only, fphouse-upload-body]
+      service: fphouse
   middlewares:
+    fphouse-upload-body:
+      buffering:
+        maxRequestBodyBytes: 9437184
```

The media-server allowlist needs no change: curated renders use the same `renders/final-vN.mp4` path.

## Accounts

Add an account on Portfolio (it shows as pending), then import the YouTube token with the command shown there
(`python3 scripts/youtube_auth.py CH05-12`) and copy `secrets/youtube-CH05-12.json` to emeruth as before.
