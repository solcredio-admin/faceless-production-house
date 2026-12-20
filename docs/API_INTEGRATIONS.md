# API integrations: requirements and limits

Initially researched 2026-11-28; reconciled with as-built code and V2 roadmap on 2026-12-17. Re-check before each phase that uses an API; platform policies and limits change often.

## YouTube (primary platform, Phase 6)

| Item | Finding | Action |
|---|---|---|
| Upload API | Data API v3 `videos.insert` | One Google Cloud project, OAuth consent screen, one token per channel |
| **Private-only lock** | Uploads from **unverified API projects created after 28 Jul 2020 are forced private** ([docs](https://developers.google.com/youtube/v3/docs/videos/insert)) | Submit the YouTube API Services audit before public publishing. Until it passes, the scheduler uploads private and a human flips visibility, or uploads go through Studio. |
| Quota | Default 10,000 units/day per project ([quota](https://developers.google.com/youtube/v3/determine_quota_cost)). Insert cost is listed inconsistently across official pages (100 units, or 1 unit in a separate upload bucket; older tables say 1,600) | Check the live Quotas page after creating the project. Even at 1,600 units, 6 uploads/day fit. |
| Visibility | Bot-approved YouTube uploads request `public` by default; account privacy settings override. Manual approvals retain configured privacy. Unverified API projects may still be forced private. | Complete YouTube's API audit for public uploads; verify actual visibility after upload |
| Analytics & Reach | YouTube Analytics API (`yt-analytics.readonly`) + YouTube Reporting API (`channel_reach_basic_a1`) | Phase 7 (analytics + `SHORTS_CONTENT_LINKS` funnel traffic) and Phase 12 (`packaging.py` daily thumbnail impression/CTR reports) |
| AI disclosure | "Altered or synthetic content" flag exists for realistic synthetic media | Set it when visuals depict realistic AI-generated people or events |
| Monetization rule | **"Inauthentic content"** (Jul 2025, clarified Jul 2026): mass-produced, template-identical or repetitive channels are removed from YPP, AI or not ([TechCrunch](https://techcrunch.com/2026/07/20/youtube-clarifies-policies-around-ai-slop-and-upsetting-videos/)) | Biggest business risk. Needs real variation per video, original research and narration with a point of view, multiple templates, and quality checks. Bot review is on by default with a manual-review toggle and fail-closed decisions. |
| YPP thresholds | Now: 1,000 subs + 4,000 watch hours/12 mo or 10M Shorts views/90 days. **From 1 Feb 2027: reportedly 8,000 hours or 20M Shorts views** ([YPP](https://support.google.com/youtube/answer/72851)) | New channels will be judged by the 2027 rules. Plan long-form from the start. |

## TikTok (adapter built, awaiting app audit)

- Content Posting API (Direct Post by chunked file upload, 32 MB chunks) and Login Kit OAuth are **built** in `backend/worker/publishing.py` (`TikTok`) and `backend/worker/accounts.py`, configurable directly on the `/accounts` page.
- **Unaudited clients: all posts are private (`SELF_ONLY`), max 5 posting users per 24 h, and the account itself must be private** ([docs](https://developers.tiktok.com/doc/content-posting-api-reference-direct-post)).
- Needs app review (`video.publish`, `user.info.basic`) **and** the separate Content Posting audit to unlock public posting.

## Instagram / Facebook (Instagram built, awaiting app review; Facebook stubbed)

- **Instagram Reels (built):** Uses the **Instagram API with Instagram Login** (`instagram_business_basic`, `instagram_business_content_publish`) in `backend/worker/publishing.py` (`Instagram`) and `/accounts` OAuth. Uploads directly via Meta's resumable upload endpoint (`rupload.facebook.com/ig-api-upload/v23.0`), so **no public video URL is required**. Because Instagram has no private post mode, the adapter refuses to publish unless the account's privacy is explicitly set to `public`. Needs an Instagram professional account + Meta app review for production use. Limit: ~50 API posts per 24 h (query `content_publishing_limit`).
- **Facebook Reels (stubbed, `NotYetApproved`):** Separate Reels Publishing API to Facebook Pages (30 posts per 24 h; [docs](https://developers.facebook.com/docs/video-api/guides/reels-publishing)). Planned for Phase 13 after Meta review.

## Research data sources

| Source | Access | Cost |
|---|---|---|
| YouTube Data API (search, videos, channels) | API key, same 10k units/day project quota. `search.list` costs 100 units. | Free |
| Google Trends | Official **Trends API is alpha, by application only** ([apply](https://developers.google.com/search/apis/trends)). No public API otherwise; scraping libraries break the terms. | Free (apply) |
| Reddit | Data API with OAuth app; free tier for non-commercial use is limited, commercial use needs an agreement | Check terms before use |
| RSS / news | Direct feeds (publisher RSS, arXiv, NASA, Smithsonian, etc.) | Free |
| Wikipedia / Wikimedia | REST API + pageviews API (good demand proxy for history and science) | Free |
| Pexels / Pixabay | API keys; licences allow commercial use with conditions | Free |

## Planned data sources for V2 Roadmap (not built; verify terms first)

Used by the Trending Formula Engine (Phase 9), Cross-Platform Analytics (Phase 13), and Owned Educational Assets (Phase 14) in [ROADMAP.md](ROADMAP.md).

- **YouTube (Phase 9 & 12):** `videos.list chart=mostPopular` (1 unit), benchmark educational channel video lists for outlier detection (1 unit per `playlistItems`/`videos` batch), `commentThreads.list` for viewer questions and high-interest timestamps (1 unit), budgeted `search.list` (100 units, cached). Request a quota increase in Phase 0 before scaling.
- **Google Trends (Phase 9):** official Trends API (alpha by application) or compliant public RSS; never scrape against terms.
- **Open Educational & Science Feeds (Phase 9 & 10):** Hacker News API, Reddit Data API (terms-checked), arXiv, NASA Media API, Wikimedia Commons, Library of Congress (for verified public-domain visual anchors with attribution).
- **TikTok & Instagram Insights (Phase 13):** platform-native analytics snapshots once app reviews pass, feeding unified percentile scores into the Formula Bandit.
- **Google Analytics 4 and Search Console (Phase 14):** for our own companion educational site, newsletter, and downloadable study guides (they do not report YouTube watch time).

## Accounts and approvals needed from the owner

1. **YouTube API Services audit** (Phase 0 — highest priority; unlocks public automated uploads) + quota increase request.
2. Connect remaining channels (e.g., CH04, CH05) on `/accounts` and keep the Google OAuth consent screen in **Production** so tokens do not expire weekly.
3. Optional: Wikipedia User-Agent contact address (repo URL or dedicated email) to lift 429 throttling.
4. Optional: Google Trends API alpha application for Phase 9.
5. For Phase 13: TikTok developer app + Content Posting audit; Meta developer app + Instagram app review (`instagram_business_content_publish`) + professional IG accounts.

## As built (updated 2026-12-17)

| Integration | Status | Notes |
|---|---|---|
| Wikipedia (categories, extracts, pageviews, external citations) | **Live** | 1 req/s, back-off on 429, 7-day category cache, batched 60d pageviews. Generic User-Agent; a contact in the UA would lift throttling. |
| Trusted second-source verification | **Live** | Follows Wikipedia external citations on Britannica, National Geographic, Smithsonian, History, `.gov`, and `.edu` with safe redirect checks. |
| RSS (MIT Tech Review, Krebs, Ars, Economist, NPR, ScienceDaily, NASA, Phys.org, Smithsonian, HistoryExtra) | **Live** | Strict matching (article title must appear in headline); +8 trending bonus. |
| Pixabay videos | **Live** | API-docs compliant: 24 h cache (`pixabay_cache`), X-RateLimit headers, local downloads, credits in descriptions/review. Used for stock-path productions when Mac Blender is busy/off. |
| Telegram bot | **Live** | Review videos with links, bot approve/reject decisions, upload confirmations, dead-job/reset alerts, watchdog alerts, daily and weekly reports. |
| n8n API | **Live** | `FPH WF-001 Research Scheduler` (06:00 Manila), synced from `n8n/workflows/` by `scripts/n8n_sync.py`. |
| YouTube Data + Analytics + Reporting APIs | **Live (private lock until audit)** | Dashboard `/accounts` OAuth + app keys; resumable uploads, custom thumbnail upload (`videos.set`), trending/competition reads, 24h/48h/7d/28d analytics + retention curves (`hook_retention`), `SHORTS_CONTENT_LINKS` traffic, and Reporting API (`channel_reach_basic_a1`) for thumbnail CTR tests. Pinning comments and setting a Short's related video are not supported by our scopes and remain manual in YouTube Studio. |
| TikTok Content Posting API | **Built, awaiting app audit** | Chunked Direct Post (`TikTok` adapter) + `/accounts` OAuth built; unaudited posts stay `SELF_ONLY`. |
| Instagram Reels API (Instagram Login) | **Built, awaiting app review** | Resumable upload via `rupload.facebook.com` (`Instagram` adapter) + `/accounts` OAuth built; requires `public` account setting and Meta app review. |
| Facebook Reels API | **Stubbed (`NotYetApproved`)** | Deferred to Phase 13 after Meta review. |
| Claude (Mac Claude Code login / Anthropic API) | **Live (Mac) / Optional (API)** | Mac uses local Claude Code login for per-scene Blender `scene_design.py` and curated storyboards. Server-side `script_revision` and `edit_decisions` API switches are built and off by default. |
