# API integrations: requirements and limits

Researched 2026-11-28. Re-check before each phase that uses an API; these change often.

## YouTube (primary platform, Phase 6)

| Item | Finding | Action |
|---|---|---|
| Upload API | Data API v3 `videos.insert` | One Google Cloud project, OAuth consent screen, one token per channel |
| **Private-only lock** | Uploads from **unverified API projects created after 28 Jul 2020 are forced private** ([docs](https://developers.google.com/youtube/v3/docs/videos/insert)) | Submit the YouTube API Services audit before public publishing. Until it passes, the scheduler uploads private and a human flips visibility, or uploads go through Studio. |
| Quota | Default 10,000 units/day per project ([quota](https://developers.google.com/youtube/v3/determine_quota_cost)). Insert cost is listed inconsistently across official pages (100 units, or 1 unit in a separate upload bucket; older tables say 1,600) | Check the live Quotas page after creating the project. Even at 1,600 units, 6 uploads/day fit. |
| Visibility | Bot-approved YouTube uploads request `public` by default; account privacy settings override. Manual approvals retain configured privacy. Unverified API projects may still be forced private. | Complete YouTube's API audit for public uploads; verify actual visibility after upload |
| Analytics | YouTube Analytics API (`yt-analytics.readonly`) | Phase 7 |
| AI disclosure | "Altered or synthetic content" flag exists for realistic synthetic media | Set it when visuals depict realistic AI-generated people or events |
| Monetization rule | **"Inauthentic content"** (Jul 2025, clarified Jul 2026): mass-produced, template-identical or repetitive channels are removed from YPP, AI or not ([TechCrunch](https://techcrunch.com/2026/07/20/youtube-clarifies-policies-around-ai-slop-and-upsetting-videos/)) | Biggest business risk. Needs real variation per video, original research and narration with a point of view, multiple templates, and quality checks. Bot review is on by default with a manual-review toggle and fail-closed decisions. |
| YPP thresholds | Now: 1,000 subs + 4,000 watch hours/12 mo or 10M Shorts views/90 days. **From 1 Feb 2027: reportedly 8,000 hours or 20M Shorts views** ([YPP](https://support.google.com/youtube/answer/72851)) | New channels will be judged by the 2027 rules. Plan long-form from the start. |

## TikTok (prepared, inactive)

- Content Posting API. **Unaudited clients: all posts are private, max 5 posting users per 24 h, and the account itself must be private** ([docs](https://developers.tiktok.com/doc/content-posting-api-reference-direct-post)).
- Needs app review (`video.publish` scope) **and** the separate Content Posting audit, which requires a compliant posting UI. Reported turnaround is days to 2 weeks.

## Instagram / Facebook (prepared, inactive)

- Instagram Graph API content publishing needs an **Instagram professional account** linked to a Facebook Page, plus Meta app review for `instagram_business_content_publish` ([docs](https://developers.facebook.com/docs/instagram-platform/content-publishing/)). Limit: 50 API posts per 24 h (some pages say 100; query `content_publishing_limit`).
- Facebook Reels: separate Reels Publishing API to Pages, 30 posts per 24 h ([docs](https://developers.facebook.com/docs/video-api/guides/reels-publishing)).
- Video source must be a public URL Meta can fetch. Our files are tailnet-only, so the adapter needs a short-lived signed URL on a public host or the resumable upload flow.

## Research data sources

| Source | Access | Cost |
|---|---|---|
| YouTube Data API (search, videos, channels) | API key, same 10k units/day project quota. `search.list` costs 100 units. | Free |
| Google Trends | Official **Trends API is alpha, by application only** ([apply](https://developers.google.com/search/apis/trends)). No public API otherwise; scraping libraries break the terms. | Free (apply) |
| Reddit | Data API with OAuth app; free tier for non-commercial use is limited, commercial use needs an agreement | Check terms before use |
| RSS / news | Direct feeds (publisher RSS, arXiv, NASA, Smithsonian, etc.) | Free |
| Wikipedia / Wikimedia | REST API + pageviews API (good demand proxy for history and science) | Free |
| Pexels / Pixabay | API keys; licences allow commercial use with conditions | Free |

## Planned data sources for the roadmap (not built; verify terms first)

Used by the trend radar in Phase 10 of [ROADMAP.md](ROADMAP.md). The full table, with what each tells us and how to access it, is there.

- **YouTube:** `videos.list chart=mostPopular` (1 unit), `commentThreads.list` for timestamp comments (1 unit), `search.list` (100 units, budget it). Ask for a quota increase before clip volume.
- **Google Trends:** official API is alpha by application; do not scrape.
- **Google Analytics 4 and Search Console:** only for our own sites, newsletter and printables; they do not report YouTube watch time.
- **Meta:** Graph API Page and Instagram insights after app review. CrowdTangle is discontinued; Meta Content Library is for approved researchers.
- **TikTok:** Creative Center trends are web pages without an official API; the Research API is for approved researchers.
- **Others:** Reddit Data API, Hacker News, Podcast Index, Twitch API, app store category charts.

## Accounts and approvals needed from the owner

1. Google Cloud project + OAuth consent screen (YouTube Data + Analytics APIs), then the **YouTube API audit** form.
2. One YouTube channel (brand account) per approved niche.
3. Google Trends API alpha application (optional; Wikipedia pageviews and YouTube search work without it).
4. Pexels and Pixabay API keys.
5. Telegram bot token (BotFather) and chat ID for notifications.
6. Later: TikTok developer app + audit; Meta app + review + professional IG accounts.

## As built (refined 2026-11-28)

| Integration | Status | Notes |
|---|---|---|
| Wikipedia (categories, extracts, pageviews) | **Live** | 1 req/s, back-off on 429. Generic User-Agent; a contact in the UA (repo URL or dedicated email) would lift throttling. Waiting on your choice. |
| RSS (MIT Tech Review, Krebs, Ars, Economist, NPR, ScienceDaily, NASA, Phys.org, Smithsonian, HistoryExtra) | **Live** | Headline counts only when it contains the matched article's title. |
| Pixabay videos | **Live** | Follows https://pixabay.com/api/docs/: 24 h response cache (`pixabay_cache`), X-RateLimit headers, `medium` downloads stored locally, per-channel category, credits in descriptions and the review page. Needs a User-Agent (Cloudflare 1010). |
| Telegram bot | **Live** | Review videos with links, bot approve/reject decisions, successful video uploads, dead-job alerts, watchdog alerts, daily and weekly reports. |
| n8n API | **Live** | `FPH WF-001 Research Scheduler` (06:00), synced from `n8n/workflows/` by `scripts/n8n_sync.py`. |
| YouTube Data + Analytics | **Built, waiting on accounts** | Adapter, OAuth helper (`scripts/youtube_auth.py`, includes the monetary scope), analytics collector. |
| TikTok / Instagram / Facebook | **Gated** | Adapters refuse to run until accounts and app approvals exist. |
