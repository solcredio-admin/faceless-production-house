# Architecture (as built, 2026-11-28)

This replaces the Phase 1 proposal; the decisions held, and the details below are what actually runs. The proposal's reasoning is in git history (`git log -- docs/ARCHITECTURE.md`).

## In one paragraph

Everything runs on **emeruth**, plus **TrueNAS** as the archive. A single Python **worker** holds the job queue (Postgres, `SKIP LOCKED`) and a **feeder** that, every minute, queues work for any stage whose input pool has items. Stages run around the clock and each fills the pool the next one pulls from. CPU-heavy stages share one runner so they never compete for the 5 cores. The local **LLM** (llama.cpp, Qwen3 4B) writes scripts from verified fact sheets. **Kokoro** speaks, **faster-whisper** times the subtitles, and **FFmpeg** renders with an ASS animation layer. Finished videos go to TrueNAS and are **test-played from the NAS**. The feedback-guided review bot processes waiting videos by default; an admin can disable it for manual review. High-confidence approvals enter the configured publishing schedule, while uncertain decisions fail closed and can be reopened manually. Bot-approved YouTube uploads are public by default unless the account has an explicit privacy setting; manually approved videos retain the configured default. YouTube may still force private uploads until its API project passes audit. Reviews and 7-day audience analytics inform subsequent scripts and bandit choices; updates are bounded and require a minimum sample. **n8n** is the backup scheduler; a watchdog and daily/weekly reports go to Telegram.

## Diagram

```mermaid
flowchart LR
  subgraph emeruth["emeruth (Hyper-V VM on calveron · 5 vCPU · 17 GiB)"]
    direction TB
    FEED["feeder (every minute)<br/>queues the next stage when its pool has work"]
    W["fphouse-worker<br/>FastAPI + job runners"]
    PG[("fphouse-db · Postgres 17<br/>data · job queue · audit log")]
    LLM["llm · llama.cpp<br/>Qwen3 4B Q4 (private)"]
    MEDIA["media · nginx (read-only NAS)"]
    ARCH["archiver<br/>verified copies · retention · housekeeping"]
    BK["backup · nightly pg_dump"]
    DASH["dashboard · Next.js"]
    N8N["n8n (existing)<br/>06:00 backup trigger"]
    TR["Traefik (existing)<br/>*.ts.solcredio.net · tailnet-only"]
  end
  NAS[("TrueNAS · FPHouse share<br/>review/ approved/ rejected/ published/ backups/")]
  EXT["Wikipedia · RSS · Pixabay<br/>YouTube APIs (when accounts exist)"]
  TG["Telegram bot"]
  YOU(("You"))

  FEED --> W
  W <--> PG
  W -- "script, titles, footage queries" --> LLM
  W --> EXT
  ARCH --> NAS
  MEDIA --> NAS
  W -- "playback check" --> MEDIA
  DASH -- "worker API" --> W
  N8N --> W
  W --> TG
  YOU --> TR --> DASH
  TR -- "/media/*" --> MEDIA
  BK --> ARCH
```

## Pipeline (production statuses)

`scripting → storyboard → tts → subtitles → assets → animating → rendering → video_qa → metadata → staging → awaiting_review → [optional bot_review] → approved → scheduled → published` (or `rejected` / `failed`; uncertain bot reviews remain for a human).

| Stage | What it does | Gate |
|---|---|---|
| research → topic_qa | Wikipedia categories + strict RSS, pageview demand, trigram dedupe | Topic QA (audience, material, sensitivity, advertiser fit, list articles) |
| start_production | Best QA-passed topic ≥ threshold; bandit picks template, hook, persona, voice speed | Active channel, in-flight cap, NAS review cap |
| script | Fact sheet from sources → LLM (persona + lessons from reviews) | Script QA: length, numbers traceable, no markup / meta narration / dashes, hook length, specificity, similarity |
| storyboard | One scene per sentence; LLM writes a concrete footage search per scene | |
| tts → subtitles | Kokoro per sentence; Whisper timings aligned to the script text | Sync ≥ 90%, inside audio, reading speed |
| assets → animating | One relevant Pixabay stock clip per scene is required; word-synced hook, callouts, and counters overlay the footage | Pixabay compliance (24 h cache, rate limits); missing footage blocks rendering |
| rendering → video_qa | Full-frame stock footage cropped to 9:16, FFmpeg 1080×1920, 8 Mbit/s cap, −14 LUFS, boxed karaoke subtitles | Media QA: size, aspect + square pixels, fps, duration, audio, loudness, peak, black/frozen frames |
| metadata → staging | Titles (LLM), description with sources + credits, hashtags | Playback check: streamed from the NAS, sha256 matches |
| awaiting_review → bot_review | Enabled by default; admin can disable for manual review. Strict review with owner examples; uncertain videos fail closed; confident outcomes lightly update arm selection, and rejection tags tighten script QA | ≥98% confidence; every technical and subtitle check must pass; unseen visual/voice quality cannot justify approval; approvals bind exact file hashes |
| awaiting_review | Human fallback; Telegram sends the video and a review link | Used when bot is disabled or abstains; human decisions remain bound to file hashes |
| schedule → publish → verify | Approved videos fill up to five distinct daily slots per enabled account as they arrive; bot-approved YouTube uploads default public, with explicit account privacy overrides; hash check before upload | Human-approved videos retain configured privacy; changed files go back to review; publication slots are capped at five per day |
| analytics → portfolio | 24 h/48 h/7 d/28 d snapshots, percentile scores, GROW/OPTIMIZE/PAUSE; 7-day audience patterns update bounded script QA targets and bandit rewards for subsequent batches | Minimum 10 videos for portfolio verdicts; medians |
| watchdog → report | Health every 10 min; daily 20:00 and weekly Monday 09:00 | Alerts once on open, once on resolve |

## Recovery: self-heal, then reset

A production never waits for a human because one stage failed.

1. **Retry:** a failed job retries immediately, up to its attempt limit (media QA runs once, render twice, the rest three times).
2. **Self-heal:** 10 minutes after a production stage dead-letters, the feeder sends the production back to the stage that can change the outcome. Video QA and subtitle-sync failures redo the narration (`tts`), missing footage redoes the `storyboard`, and everything else (script QA, LLM or network outages, a full disk) reruns its own stage. Each rework is an `auto_rework` event.
3. **Give up on one video:** after 3 reworks the production is `failed` (`auto_failed` event and a Telegram message). Failed productions don't count toward the in-flight cap, so one bad video can't block its channel.
4. **Reset the channel:** if 3 or more productions of a channel fail for good within 12 hours and none reaches review, the feeder clears that channel's in-flight productions (skipping any with a running job) and `start_production` refills it from fresh topics. This runs at most once per 12 hours per channel, logs a `pipeline_reset` event and sends a Telegram alert. Manual trigger: `POST /channels/{id}/reset` on the worker API.

Problems a reset can't fix (no topic above the threshold, the LLM down for hours) still show up in the watchdog and the daily report.

## Planned additions (see ROADMAP.md)

No code yet. The new lines reuse the pull-based design: a source (own video, permitted episode, live buffer, kids curriculum lesson) fills a pool, a feeder stage turns it into a `clip` or `lesson` production, and the existing render, QA, review, publish and analytics stages finish it. New pieces: a rights registry checked at ingestion, a trend pool filled by the trend radar, a moment finder and reframer for clips, a curriculum table and kids QA gate for lessons, and a fast render lane on the Mac for live clips.

## Where things live

| Thing | Location |
|---|---|
| Code | `github.com/solcredio-admin/faceless-production-house` (public) |
| Stack | emeruth `~/compose/fphouse/` (compose.yaml, `.env` chmod 600, `secrets/` chmod 700, archiver.sh, media.conf) |
| Worker build source | emeruth `~/fphouse-src` (worker image built locally; dashboard image from GHCR CI) |
| Working files / models / backups | emeruth `~/fphouse-data/{work,models,backups}` |
| Backups | `backup` checks hourly and dumps when the newest is older than 23 h (restart-proof); 14 days local, 90 days on TrueNAS; restore tested by `tests/phase2_smoke.sh` |
| Archive | TrueNAS TrueNAS share `FPHouse` over NFS 4.1 (Mapall `fphouse`), same LAN as emeruth |
| Network | own Docker network `fphouse` with an explicit subnet (emeruth's default address pools are exhausted) |
| Browser access | `https://fphouse.ts.solcredio.net` (Traefik routers `fphouse`, `fphouse-media`, both `tailnet-only`) |
| Worker API | emeruth's tailnet address, port 3023, bearer token |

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

## Video quality (2026-12-15)

- **Hook:** the writer proposes 5 opening lines; the best one of at most 12 words opens the script. Learned QA profiles can tighten the cap, never loosen it.
- **Variety:** each script gets an angle not used by the channel's last two, plus the channel's own `strategy.angle`. One trusted page cited by the Wikipedia article is added to the fact sheet when its title names the topic.
- **Cuts:** a scene's clip is shown as shots of about 2.5 s (`settings.render.max_shot_s`), each framed differently. Stock footage only; Blender scenes are unchanged.
- **Sound:** `backend/worker/sound.py`. Put tracks you have the rights to in `/work/library/music`; without any, a chord bed is synthesised. Effects are synthesised. `settings.render.music` / `sfx` set to false turn them off. Curated uploads are unchanged.
- **Topics:** YouTube and RSS candidates get +8 (`settings.topic_scoring.trending_bonus`). YouTube is read through `YOUTUBE_API_KEY` or a connected channel's sign-in.
- **Retention:** snapshots store YouTube's retention curve; the share still watching a tenth of the way in counts in the 7-day score, and the best and worst openings go into the next hooks.

## Overview statistics

The Overview page has tabs (Videos, Statistics, Channels, Reports). Statistics reads `GET /stats` (`backend/worker/stats.py`): throughput per hour comes from the permanent `events` and `publications` rows; queue, worker and AI-spend gauges come from `stats_samples`, one row per 5 minutes written by the feeder and deleted after 8 days.

## Storage retention

emeruth is a work drive; the NAS is the permanent store. `deploy/archiver.sh` enforces this every minute (settings `storage` and `ops`):

| State | NAS | emeruth |
|---|---|---|
| failed | never copied | deleted after `failed_days` (3) |
| rejected | deleted after `rejected_days` (3) | removed `local_keep_days_after_archive` (1) day after the NAS copy is verified |
| published | renders, subtitles, metadata kept forever; raw footage (`assets/`) deleted after `published_raw_days` (7) | as rejected |
| approved, scheduled, in review | kept | kept until published (the publisher uploads from the local copy) |

When emeruth has less than `ops.local_min_free_gb` free, the grace periods drop to zero for verified and failed projects.
