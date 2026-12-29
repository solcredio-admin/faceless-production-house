# Architecture (as built, updated 2026-12-17)

This replaces the Phase 1 proposal; the decisions held, and the details below reflect what actually runs after Phases 1–8 plus the December 2026 Mac Blender, curated studio, video-quality, and multi-platform upgrades. The proposal's reasoning is in git history (`git log -- docs/ARCHITECTURE.md`). For an evaluation against the studio's Vision & Mission, see [SYSTEM_ASSESSMENT.md](SYSTEM_ASSESSMENT.md).

## In one paragraph

Core orchestration runs on **emeruth**, **TrueNAS** is the permanent archive, and an optional **Mac render worker** connects over Tailscale for Blender 3D scenes and curated storyboards. Both **emeruth** (via host-side `scripts/cli_bridge.py`) and the Mac run `scripts/claude_cli.py` in **round-robin** mode (`claude -p` ↔ `agy -p` with automatic rate-limit cooldown failover), and `backend/worker/llm.py` automatically falls back to local `llama.cpp` (Qwen3 4B) if both subscriptions hit limits so production never stalls. A single Python **worker** holds the job queue (Postgres 17, `SKIP LOCKED`) and a **feeder** that continuously queues work for any stage whose input pool has items. Stages run around the clock and each fills the pool the next one pulls from. CPU-heavy stages on emeruth share dedicated single-concurrency runners so they never starve the 5 vCPUs. The local **LLM** (llama.cpp, Qwen3 4B) writes scripts from verified multi-source fact sheets (Wikipedia + trusted second sources, or `direct_news` AI/tech RSS feeds for `CH06`, with optional Claude `script_revision` / `edit_decisions` switches). **Kokoro** speaks with distinct per-channel voices (including dual-voice `HOST` / `AGY` dialogues for `CH06`), **faster-whisper** times the subtitles, and **sound.py** mixes a ducked music bed plus licensed/synthesized SFX. Visuals run hybrid per production: when the Mac is online and below its backlog cap, Claude/`agy` designs custom animated 3D scenes (`worker/mac/scene_design.py`) rendered in Blender across 5 registered styles (`blender-3d`, `flat-2d`, `vox-explainer`, `stick-figure`, and `dialogue-3d` featuring low-poly 3D talking heads with word-synced lip/gesture animation, shot/reverse-shot DOF cameras, and the unified Antigravity-logo **Agy** character preset, plus custom styles from reference videos analyzed in an isolated `sandbox` container); otherwise emeruth renders Pixabay stock footage with FFmpeg and an ASS animation layer. Curated uploads (16:9 talking-head videos up to 10 min or 9:16 scripts) share the same sandboxed ingest, review cut-editor, and publishing stack. Finished videos go to TrueNAS and are **test-played from the NAS**. A feedback-guided review bot runs by default (fail-closed at >=98% confidence, admin toggleable); human review and an interactive cut editor remain available on the public password-protected dashboard (`fphouse.solcredio.net` / `review.solcredio.net`, plus Tailscale). Publishing adapters are built for **YouTube**, **TikTok**, and **Instagram** (up to 5 slots/day; public uploads depend on platform audits). Reviews and 7-day YouTube analytics (including retention curves) inform subsequent hooks, QA profiles, and Thompson-sampling bandit choices. **n8n** is the backup scheduler; a watchdog and daily/weekly reports go to Telegram.

## Diagram

```mermaid
flowchart LR
  subgraph emeruth["emeruth (Hyper-V VM on calveron · 5 vCPU · 17 GiB)"]
    direction TB
    FEED["feeder (every minute)<br/>queues the next stage when its pool has work"]
    W["fphouse-worker<br/>FastAPI + job runners"]
    SBX["sandbox (no network)<br/>ffprobe/ffmpeg for uploads & style refs"]
    PG[("fphouse-db · Postgres 17<br/>data · job queue · audit log")]
    LLM["llm · llama.cpp<br/>Qwen3 4B Q4 (private)"]
    MEDIA["media · nginx (read-only NAS)"]
    ARCH["archiver<br/>verified copies · retention · housekeeping"]
    BK["backup · hourly check / 23h pg_dump"]
    DASH["dashboard · Next.js<br/>3D Worker Town · Review · Portfolio · Accounts · Styles"]
    N8N["n8n (existing)<br/>06:00 backup trigger"]
    TR["Traefik (existing)<br/>*.ts.solcredio.net · tailnet-only"]
  end
  MAC["Mac render worker (optional, Tailscale)<br/>Blender 4 looks · Claude scene design · curated storyboard"]
  CADDY["averion Caddy (public HTTPS)<br/>fphouse.solcredio.net · review.solcredio.net"]
  NAS[("TrueNAS · FPHouse share<br/>review/ approved/ rejected/ published/ curated/ backups/")]
  EXT["Wikipedia · Second sources · RSS · Pixabay<br/>YouTube · TikTok · Instagram APIs"]
  TG["Telegram bot"]
  YOU(("You / Reviewers"))

  FEED --> W
  W <--> PG
  W -- "script, hooks, titles, footage queries" --> LLM
  W <--> SBX
  MAC <-- "tailnet /remote API" --> W
  MAC -- "verified staging copy" --> NAS
  W --> EXT
  ARCH --> NAS
  MEDIA --> NAS
  W -- "playback check" --> MEDIA
  DASH -- "worker API + media proxy" --> W
  DASH --> MEDIA
  N8N --> W
  W --> TG
  YOU --> TR --> DASH
  YOU --> CADDY --> DASH
  TR -- "/media/*" --> MEDIA
  BK --> ARCH
```

## Pipeline (production statuses)

- **Automated Shorts (`source='auto'`):** `scripting → storyboard → tts → subtitles → assets → animating → rendering → video_qa → metadata → staging → awaiting_review → [optional bot_review] → approved → scheduled → published` (or `rejected` / `failed`; uncertain bot reviews remain for a human).
- **Curated long-form video (`source='video'`):** `ingest → transcribe → detect → storyboard (Mac Claude or rule-based) → assets → rendering → video_qa → metadata → staging → awaiting_review` (always human review; see [CURATED.md](CURATED.md)).
- **Curated script (`source='script'`):** skips LLM script generation and fact checking, then joins `storyboard → tts → subtitles → assets → animating → rendering → ...` (always human review).

| Stage | What it does | Gate |
|---|---|---|
| research → topic_qa | Wikipedia categories (7d cached, +1 subcat) + strict RSS (or `direct_news` fresh AI/tech RSS for CH06) + YouTube `mostPopular` charts & competition, batched 60d pageviews, trigram dedupe | Topic QA (audience, material / `direct_news` summary, sensitivity, advertiser fit, no list articles) |
| start_production | Best QA-passed topic ≥ threshold (approved topics first); bandit picks template, hook, persona, voice speed (and style when `style_arms` is on and channel does not set `lock_style`) | Active channel, in-flight cap, NAS review cap |
| script | Wikipedia + trusted second-source fact sheet (or allowlisted AI news article + summary + psychology fallback for `direct_news`) → 5-candidate hook pick (≤12 words) + LLM script or 2-speaker `HOST:`/`AGY:` dialogue (angle rotation, channel POV, review + retention lessons; optional 5-part `script_revision`) | Script QA: length, numbers traceable, no markup / meta narration / dashes, hook length, specificity, similarity, dialogue alternation |
| storyboard | One scene per sentence (or speaker-locked turn for dialogue channels); local LLM writes concrete footage queries (optional Claude `edit_decisions` cuts/cues) | |
| tts → subtitles | Kokoro per sentence with spoken-English normalization (distinct per-channel voices CH01–CH05; dual-voice `am_michael` + `bf_emma` for CH06); Whisper timings aligned to clean display text | Sync ≥ 90%, inside audio, reading speed, line length |
| assets → animating | Decides `productions.visuals` once: `blender` (Mac online, <2 backlog, style set) or `stock` (Pixabay clips matching tags). Prepares mood-matched music bed + licensed/synth SFX via `sound.py` and motion plan (`speech_spans`, speaker locks, character preset) / ASS overlays | Pixabay compliance (24 h cache, rate limits); missing stock blocks stock render; revised Blender waits for Mac |
| rendering → video_qa | **Mac path:** Claude Pro (auto-failover to `agy` CLI) designs per-scene 3D props & dialogue camera direction (`scene_design.py`), Blender renders in the channel's look (`blender-3d`, `flat-2d`, `vox-explainer`, `stick-figure`, `dialogue-3d` with talking-head duo & unified Agy character), composited with ffmpeg. **Emeruth path:** stock shots (~2.5 s reframed cuts) + ASS animation + ducked music/SFX, 1080×1920, 8 Mbit/s cap, −14 LUFS, boxed karaoke captions | Media QA: size, aspect + square pixels, fps, duration, audio, loudness, peak, black/frozen frames |
| metadata → staging | LLM titles + per-niche caption rules (`captions.py`), description with sources + credits, hashtags, frame thumbnail | Playback check: streamed from the NAS, sha256 matches |
| awaiting_review → bot_review | Enabled by default (5 min human window); admin toggleable. Strict text + technical/subtitle QA review with owner examples; cannot inspect frames/audio; uncertain decisions fail closed | ≥98% confidence; every technical and subtitle check must pass; approvals bind exact file hashes |
| awaiting_review (human studio) | Web review center + Telegram preview; interactive cut editor (draggable clip edges, caption typo fixes, phone safe zone, timestamped notes), frame/custom thumbnail picker, per-video `publish_at` | Human decisions remain bound to file hashes; curated uploads always stay human-reviewed |
| schedule → publish → verify | Approved videos fill up to 5 daily slots per enabled account (`09:00–21:00` default) or reviewer `publish_at`; hash check before upload; adapters for **YouTube**, **TikTok**, **Instagram** (Facebook stubbed) | Changed files return to review; unique `(production, account)` constraint; platform audits govern public visibility |
| analytics → portfolio | YouTube 24h/48h/7d/28d snapshots + retention curves (`hook_retention` weighted 30), percentile scores, GROW/OPTIMIZE/PAUSE; 7-day patterns update QA targets, hook prompts, and bandit rewards | Minimum 10 videos for portfolio verdicts; medians |
| watchdog → report | Health every 10 min; daily 20:00 and weekly Monday 09:00 Manila reports | Alerts once on open, once on resolve |

## Recovery: self-heal, then reset

A production never waits for a human because one stage failed.

1. **Retry:** a failed job retries immediately, up to its attempt limit (media QA runs once, render twice, the rest three times).
2. **Self-heal:** 10 minutes after a production stage dead-letters, the feeder sends the production back to the stage that can change the outcome. Video QA and subtitle-sync failures redo the narration (`tts`), missing footage redoes the `storyboard`, and everything else (script QA, LLM or network outages, a full disk) reruns its own stage. Each rework is an `auto_rework` event.
3. **Give up on one video:** after 3 reworks the production is `failed` (`auto_failed` event and a Telegram message). Failed productions don't count toward the in-flight cap, so one bad video can't block its channel.
4. **Reset the channel:** if 3 or more productions of a channel fail for good within 12 hours and none reaches review, the feeder clears that channel's in-flight productions (skipping any with a running job) and `start_production` refills it from fresh topics. This runs at most once per 12 hours per channel, logs a `pipeline_reset` event and sends a Telegram alert. Manual trigger: `POST /channels/{id}/reset` on the worker API.

Problems a reset can't fix (no topic above the threshold, the LLM down for hours) still show up in the watchdog and the daily report.

## Episodes and the Shorts cut from them (Phase 12)

Settings: `settings.content.long`. New episodes need `enabled`; `clips` and `package_test` act on any published episode.

1. **Episode:** a topic whose Short scored at least `min_topic_audience_score` after 7 days gets a `long-16x9` production, one at a time. `longform.py` writes an outline, then each chapter, and checks every number against the fact sheet; `timestamps()` anchors the first chapter at `0:00`. `review_bot` inspects up to 45 verified facts and 10,000 script characters for episodes.
2. **Render:** `worker/mac/chapters.py` draws chapter by chapter and keeps finished ones in `WORK_DIR/chapters/<production>` until the upload is verified, so a retry only draws what is missing. The key covers a chapter's inputs, not the renderer's code: clear that folder after changing the renderer while an episode is unfinished.
3. **Shorts:** once the episode is public, the `clips` job picks whole scenes from its chapters and starts up to three child productions (`productions.parent_id`), and more from other parts when the 7-day retention curve is in. They are drawn fresh in 9:16 and go through normal QA and review.
4. **Thumbnails:** three per episode (`packaging.py`), all shown on the review page. `package_test` shows each for `package_days`, aggregates daily impressions and impression-weighted CTR from the YouTube Reporting API (`channel_reach_basic_a1`), keeps the winner, and is idempotent once settled. Results feed the choice of the next archetypes.

## Planned additions (see ROADMAP.md V2)

The roadmap refocuses on the studio's Vision & Mission (automated, trending-formula-driven edutainment):
- **Phase 9 (Trending Formula Engine):** multi-signal `trends` pool (beyond mandatory Wikipedia matches), educational outlier & structural formula extractor, and a versioned `formulas` registry plugged into the bandit.
- **Phase 10 (Edutainment Craft Upgrade):** dual-value entertainment + educational QA rubric, TTS speech normalization, data-driven Blender visuals (charts, timelines, scales, maps) plus optional public-domain archive anchors, and mood-matched licensed music + `sfx/manifest.json` sound packs.
- **Phase 11 (Multimodal Autonomous QA):** frame + audio inspection for `review_bot.py`, surgical single-stage auto-revision via `revise.py`, and graduated per-channel autonomy tiers with retention/rejection circuit-breakers.
- **Phase 13 (Multi-Platform & Localization):** activating audited TikTok/Instagram adapters, platform-native safe zones/captions, unified cross-platform analytics, and localization of top evergreen episodes.
- **Phase 14 (Growth Loops & Sponsorships):** learning playlists/series, viewer-question research loop, brand sponsorships, and companion educational web assets measured via GA4/GSC.

## Where things live

| Thing | Location |
|---|---|
| Code | `github.com/solcredio-admin/faceless-production-house` (public) |
| Stack | emeruth `~/compose/fphouse/` (`compose.yaml`, `.env` chmod 600, `secrets/` chmod 700, `archiver.sh`, `backup.sh`, `media.conf`) |
| Container images | GHCR CI builds both `fphouse-dashboard:latest` and `fphouse-worker:latest` (plus `sandbox` service from the worker image) |
| Working files / models / styles / backups | emeruth `~/fphouse-data/{work,models,styles-extra,backups}` |
| Backups | `backup` checks hourly and dumps when the newest is older than 23 h (restart-proof); 14 days local, 90 days on TrueNAS; restore tested by `tests/phase2_smoke.sh` |
| Archive | TrueNAS share `FPHouse` over NFS 4.1 (Mapall `fphouse`), same LAN as emeruth; curated uploads mounted via host rslave bind (`/home/don/fphouse-nas`) |
| Network | own Docker network `fphouse` with an explicit subnet (emeruth's default address pools are exhausted); `sandbox` uses `network_mode: none` |
| Browser access | Public password-protected `https://fphouse.solcredio.net` (full studio) and `https://review.solcredio.net` (review only) via averion Caddy; tailnet `https://fphouse.ts.solcredio.net` via Traefik |
| Worker API | emeruth's tailnet address, port 3023, bearer token (also serves `/remote/*` for the Mac render worker) |
| Mac render worker | `worker/mac/` running under launchd (`caffeinate`), connects to Worker API over Tailscale and stages verified renders to NAS |

## Capacity (measured under the stress test)

About **3.75 CPU-minutes per Short**: script 96 s, render 40 s, voice 27 s, playback check 13 s, footage 14 s, storyboard 13 s, titles 10 s, subtitles 6 s, media QA 6 s. With the heavy stages serialized, emeruth delivers **about 7 review-ready Shorts an hour** while also running research. At full load emeruth sits at a load of ~6–8 on 5 cores, which is fine for a batch system but leaves little headroom for its other services. The LLM needs up to ~6 GiB at peak (cap 7.5 GiB). For normal operation (4 channels × 1–2 videos a day), the box is idle most of the day.

## Costs

$0 in software and APIs; paid AI spend so far **$0.00** across 265 LLM calls. Marginal electricity is well under $1 per 30 videos. The real cost is review time.

## Foundation refinements (2026-11-28)

- **Backups** no longer depend on container uptime (the old 24 h sleep reset on every restart).
- **Indexes** on the feeder's hot paths (productions by status, topics by channel and status, events by action and time, finished jobs).
- **Retention:** done and failed jobs are deleted after 30 days in the daily report job; dead jobs and the `events` audit log stay.
- **Healthchecks** on the worker (`/health`) and media server, visible in Docker, Dockge and Dozzle; the watchdog remains the alerting path.
- **No silent dead ends:** media QA runs once (deterministic), render twice; a script that fails a check on every attempt relaxes that channel's QA taste right away. The refinement found 10 videos stuck behind dead QA jobs (dark footage read as black frames, one peak overshoot, specificity on abstract topics); all were released.
- **Acceptance test re-run under full load:** 10/10.

## Research refinements (2026-11-28)

- **Supply had run dry** for 3 of 4 channels: random sampling of category members picked long-tail pages that failed the audience check, and History's seeds held ~70 articles.
- **Now:** broader seeds plus one subcategory level, category membership cached 7 days (`wiki_category_cache`), and candidates **ranked by real 60-day demand** from batched pageviews (50 articles per request). History went from ~70 to 1,469 fresh articles; a run checks 600 in ~12 requests.
- **Pool rule fixed:** research tops up based on the same pool production draws from (QA-passed, unused, at or above the production threshold).
- **Verified:** n8n's 06:00 run succeeded; History run scored 14 above-the-bar topics (for example Costa Concordia, 81k views).
- **Open:** Wikipedia throttles anonymous bots; a contact in the User-Agent would lift it. Disaster topics are now common in History; consider routing them to human review for advertiser suitability.

## Production stall and resilience (2026-12-11)

- **What happened:** from 8 December nothing new started. All 97 in-flight productions sat behind dead jobs that waited for a human, and they still held slots under the stress-test cap (40 per channel), so CH01 and CH02 were full. CH03 and CH04 had no topic at the 62 threshold.
- **Main cause:** render darkened every scene with a flat brightness offset, which crushed dark stock footage to pure black and failed media QA (`no_black_frames`) on about 40 videos. Render now scales luma above black (`lutyuv`); `colorlevels` was tried and segfaults in this FFmpeg build.
- **Fixes:** the self-heal and reset protocol above; `min_topic_score` lowered to 60 (owner, 2026-12-11).

## Video quality & studio wave (2026-12-15 to 2026-12-16)

- **Hook:** the writer proposes 5 opening lines; the best one of at most 12 words opens the script. Learned QA profiles can tighten the cap, never loosen it.
- **Variety:** each script gets an angle not used by the channel's last two, plus the channel's own `strategy.angle` (CH01–CH05). One trusted page cited by the Wikipedia article is added to the fact sheet when its title names the topic.
- **Cuts:** a scene's clip is shown as shots of about 2.5 s (`settings.render.max_shot_s`), each framed differently (stock footage path).
- **Blender-first visuals & talking-head duo:** `settings.render.visuals` defaults to `"blender"` per production (`productions.visuals`); the Mac worker uses Claude Pro (`claude -p`) with automatic failover to Antigravity (`agy -p`, plus optional `roundrobin` balancing via `scripts/claude_cli.py`) to direct custom primitive topic props and two expressive low-poly 3D talking-head characters (`worker/mac/motion/characters.py`, `worker/mac/scene_design.py`) across 5 registered styles (`blender-3d`, `dialogue-3d`, `flat-2d`, `vox-explainer`, `stick-figure`). Talking-head scenes feature word-synced mouth/gesture animation (`speech_spans`), cozy lamp-lit or minimalist studio sets, and directed shot/reverse-shot camera cuts with shallow depth of field (`two_shot`, `ots_a`, `ots_b`, `closeup_a`, `closeup_b`, `prop_focus`), while emeruth renders stock productions in parallel when the Mac is busy or offline. Revised Blender videos wait for the Mac.
- **Styles from reference:** `/styles` lets admins analyze a video URL or uploaded clip (<=150 s) inside the isolated `sandbox` container and approve numeric style drafts without keeping reference media.
- **Sound:** `backend/worker/sound.py` mixes licensed music from `/work/library/music` (or a synthesized chord bed fallback) ducked under voice, plus synthesized SFX (`sfx_hit`, `sfx_whoosh`, `sfx_pop`), on both automatic and curated talking-head videos. `settings.render.music` / `sfx` toggle either off.
- **Captions & voices:** `backend/worker/captions.py` adds per-niche caption rules (keyword phrases, hashtags toggle, sample titles); boxed captions guard against multi-line overlap; each channel (CH01–CH05) has a distinct Kokoro narrator voice.
- **Review studio & curated cut editor:** interactive timeline strip with draggable clip edges, caption typo fixes (new transcript version), phone safe-zone overlay, timestamped review notes mapped to spoken words, frame/custom thumbnail picker, per-video `publish_at` with slot preflight, and live edit log.
- **Topics & retention:** YouTube and RSS candidates get +8 (`settings.topic_scoring.trending_bonus`). YouTube is read through `YOUTUBE_API_KEY` or a connected channel's sign-in. Snapshots store YouTube's retention curve; `hook_retention` (share still watching at 10% elapsed, weight 30) feeds into the 7-day score, and the best/worst openings go into future hook prompts.
- **Multi-platform adapters:** TikTok Direct Post (chunked file upload) and Instagram Reels (Instagram Login + resumable upload via `rupload.facebook.com`) adapters and `/accounts` OAuth flows are built, awaiting platform app reviews/audits.

## Overview statistics & 3D Worker Town

The landing page (`/`) renders the 3D voxel Worker Town (React Three Fiber; see [WORLD.md](WORLD.md)). The read-only Overview page (`/portfolio`) has tabs (Videos, Statistics, Channels, Reports). Statistics reads `GET /stats` (`backend/worker/stats.py`): throughput per hour comes from the permanent `events` and `publications` rows; queue, worker and AI-spend gauges come from `stats_samples`, one row per 5 minutes written by the feeder and deleted after 8 days.

## Storage retention

emeruth is a work drive; the NAS is the permanent store. `deploy/archiver.sh` enforces this every minute (settings `storage` and `ops`):

| State | NAS | emeruth |
|---|---|---|
| failed | never copied | deleted after `failed_days` (3) |
| rejected | deleted after `rejected_days` (3) | removed `local_keep_days_after_archive` (1) day after the NAS copy is verified |
| published | renders, subtitles, metadata kept forever; raw footage (`assets/`) deleted after `published_raw_days` (7) | footage removed at once, the rest as rejected |
| approved, scheduled | kept | small files only; the video comes back `local_fetch_hours` (24) before its upload |
| in review | kept | kept; anything missing is fetched back |

Footage and videos leave emeruth only after the NAS copy matches the sha256 recorded when the file was made, up to 60 files a minute. If the NAS is away, nothing is removed and uploads due within `local_fetch_hours` still work. `tests/archiver.sh` covers these rules.

When emeruth has less than `ops.local_min_free_gb` free, the grace periods drop to zero for verified and failed projects.
