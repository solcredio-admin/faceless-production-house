# Architecture proposal v1 (awaiting approval)

Nothing in this document is installed yet, except the progress dashboard.

## One-paragraph summary

Everything runs on **emeruth**, plus **TrueNAS** for the archive. The **existing n8n** orchestrates. A new **FPHouse stack** of three containers (Postgres, a Python worker/API, and the Next.js dashboard) does the work. Workers are CPU-only: llama.cpp (4B models), Kokoro/Piper TTS, faster-whisper and FFmpeg run inside the worker container, one heavy job at a time. Postgres is the source of truth and also the job queue. Files live on emeruth scratch while being made and move to TrueNAS after approval. Only the dashboard is reachable in a browser, and only on the tailnet.

## Diagram

```mermaid
flowchart LR
  subgraph tailnet["Tailscale / LAN only"]
    subgraph emeruth["emeruth (VM on calveron, 5 vCPU, 17 GiB)"]
      N8N["n8n (existing)<br/>schedules + workflows"]
      API["fphouse-worker<br/>FastAPI + job loop<br/>llama.cpp · Kokoro · Piper<br/>faster-whisper · FFmpeg"]
      PG[("fphouse-db<br/>Postgres 17<br/>data + job queue")]
      DASH["fphouse-dashboard<br/>Next.js: progress, review,<br/>approval, analytics"]
      SCR[/"/srv/fphouse/work<br/>scratch"/]
      TR["Traefik (existing)"]
    end
    NAS[("TrueNAS 10.10.1.29<br/>/content-production archive")]
  end
  YT["YouTube Data +<br/>Analytics APIs"]
  SRC["Research sources<br/>YouTube API · RSS · Wikipedia<br/>Pexels · Pixabay"]
  TG["Telegram"]
  YOU(("You<br/>desktop / phone"))

  N8N -- "POST /jobs, poll status" --> API
  API <--> PG
  DASH <--> PG
  DASH -- "approve → webhook" --> N8N
  API --> SCR
  API -- "archive after approval" --> NAS
  API --> SRC
  N8N -- "upload, schedule, stats" --> YT
  N8N --> TG
  YOU -- "https://fphouse.ts.solcredio.net" --> TR --> DASH
  TG -. "review link" .-> YOU
```

## Where each component runs

| Component | Machine | Docker? | Notes |
|---|---|---|---|
| A. Orchestration | emeruth: existing **n8n** | already Docker | Add workflows only. No n8n config change. |
| B. Research & data collection | emeruth: fphouse-worker (`research` jobs) | yes | API polling, scoring, dedupe in Python. |
| C. Local AI inference | emeruth: fphouse-worker (`llm` jobs, llama.cpp) | yes | One model in RAM at a time (≤ 5 GiB). |
| D. TTS | emeruth: fphouse-worker (`tts` jobs) | yes | Kokoro default, Piper fallback. |
| E. Rendering | emeruth: fphouse-worker (`render` jobs) | yes | FFmpeg. Concurrency 1 (2 only if load allows). |
| F. Database | emeruth: **new fphouse-db** | yes | Not shared with other apps. Nightly dump to NAS. |
| G. File storage | emeruth scratch + **TrueNAS** archive | n/a | Needs an NFS or SMB share created on TrueNAS. |
| H. Dashboard & analytics | emeruth: fphouse-dashboard | yes (running) | Traefik `tailnet-only`. |

Why not a separate VM: calveron is a 6-core i5-8400 and emeruth already has 5 cores. A second VM adds no CPU. If isolation is ever needed, give the worker container a CPU quota instead.

## Recurring costs

| Item | Cost |
|---|---|
| All software (n8n, Postgres, llama.cpp, Kokoro, Piper, faster-whisper, FFmpeg, Next.js) | $0, self-hosted, open source |
| YouTube Data/Analytics API, Pexels, Pixabay, Wikipedia, Telegram | $0 (free tiers) |
| Paid LLM | $0 by default |
| Music | $0: YouTube Audio Library and Pixabay Music (licences logged per file) |
| Electricity (marginal) | Assumption: +40 W for ~3 h/day ≈ 3.6 kWh/month. At about ₱12/kWh that's ~₱45 (~$0.80) a month. Replace with your real rate. |
| **Estimated cost per 30 videos** | **≈ $0 cash + < $1 electricity** |

The real cost is **your review time**: about 3–5 minutes per Short and 10–15 minutes per long-form video.

## Resource requirements (fphouse stack on emeruth)

| | Idle | Peak (one heavy job) |
|---|---|---|
| CPU | ~0 | 5 cores for 1–6 min per job |
| RAM | ~0.5 GiB (Postgres + API + dashboard) | +5 GiB with a 4B model loaded |
| GPU | none | none |
| emeruth disk | ~3 GB (images + models) | +5 GB scratch for in-flight projects |
| TrueNAS | grows ~0.15 GB per Short, ~1–2 GB per long-form | 80 Shorts + 20 long-form/month ≈ **30–50 GB/month** |

## Things you need to do (accounts and approvals)

1. **TrueNAS**: create a dataset `content-production` and an **NFS share** for 10.10.1.58 (NFS service is currently off), or tell me to use SMB.
2. **Google Cloud project** with YouTube Data API v3 + YouTube Analytics API, an OAuth consent screen, and an API key. Then submit the **YouTube API audit**, because uploads stay private until it passes.
3. **YouTube channels** (brand accounts) for the approved niches.
4. **Pexels + Pixabay** API keys (free).
5. **Telegram bot** token and chat ID.
6. Optional: Google Trends API alpha application.
7. Decide whether to fix emeruth's **Docker address pools** (one Docker restart, ~1 min downtime for all containers). Not required; the stack can share one network.

## Deployment sequence (after approval)

1. **Phase 2 (foundation, ~3–4 days):** fphouse-db + migration 0001 + nightly backup; fphouse-worker skeleton (health, jobs API, heartbeats); n8n WF-024 (errors → Telegram); NAS mount with an outage-safe archive step. *Done when:* a test job goes queued → running → done, survives a container restart, and a DB backup restores.
2. **Phase 3 (research, ~1 week):** collectors (YouTube API, RSS, Wikipedia pageviews), scoring engine with configurable weights, duplicate detection, topic QA, topic approval page. *Done when:* ≥ 50 scored topics per approved channel with evidence links, and quantitative niche scores replace the desk scores.
3. **Phase 4 (content, ~1 week):** fact sheet → script → script QA, storyboard JSON, Kokoro voices per channel, subtitles. *Done when:* 10 scripts per channel pass QA, with the writer A/B results recorded.
4. **Phase 5 (video, ~1–2 weeks):** 3 visual templates per format, FFmpeg renderer, audio mix and ducking, thumbnails, media QA. *Done when:* 10 videos pass automated QA with no manual edits.
5. **Phase 6 (publishing):** approval center, YouTube adapter, scheduling, verification. *Done when:* 5 approved videos are published on schedule, verified by API.
6. **Phase 7–8:** analytics, portfolio scoring, main dashboard (including the animated worker office), then autonomous daily operation.

## Strategy changes the evidence forces (vs. the brief)

1. **Long-form from the start**, Shorts as funnels. Shorts RPM is ~$0.04–$0.45, and YPP thresholds reportedly double in Feb 2027.
2. **Launch 2–3 channels, not 4.** Recommended: Science & engineering + History; Business & finance third with strict disclaimers; AI & tech on hold (see NICHE_RESEARCH.md).
3. **Variation is a requirement, not polish.** YouTube's "inauthentic content" rule removes template-identical channels from monetization. Multiple templates, hooks and visual styles per channel are tracked in the DB and enforced by a similarity check before render.
4. **Reverse proxy is Traefik on emeruth** (the brief said Caddy). Caddy on averion is only for public sites and isn't used by FPHouse.
