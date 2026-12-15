# Roadmap (written 2026-12-15)

Phases 1 to 8 are built and running (see the Build page and [ARCHITECTURE.md](ARCHITECTURE.md)). Phase 9 (brand sponsorships) is planned. This document adds **Phases 10 to 16**: a clipping line, a kids line, live clips, and the data and rights layer they all share. Nothing here is built yet. No code changes were made when this was written.

Evidence level: the policy and API facts below come from the existing research docs and general knowledge of the platforms. Each phase starts with a "verify first" step that re-checks them, because platform rules change often (see [API_INTEGRATIONS.md](API_INTEGRATIONS.md)).

## The short version

Build in this order. Each step reuses what the one before it proved.

| # | Phase | Size | Why here |
|---|---|---|---|
| 0 | Close the open gates: YouTube API audit, first real reviews, Phase 8 bake-in | S | Public uploads and real analytics gate everything else. Clips and kids videos are worthless if they upload private. |
| 10 | Rights registry, trend radar, data connectors | M | Every new line needs "may we use this?" and "is it trending?" answered by data, not guesses. |
| 11 | Clip engine on our own long-form | M | Zero rights risk. Proves moment detection, 9:16 reframing, animated captions and per-clip metadata on content we own. |
| 12 | Kids learning channels (alphabet, phonics, reading, rhymes) | M | Deterministic, no rights problem, reuses Blender styles and the karaoke subtitle engine. Needs the strictest QA. |
| 13 | Podcast and long-form clipping channels (permitted sources) | L | Same engine as Phase 11, plus ingestion, speaker handling and a permission workflow. |
| 14 | Live stream clips | L | Hardest: rolling capture, real-time scoring, minutes-to-publish. Only after Phase 13 works on recordings. |
| 15 | Multi-platform and localization | M | Same finished clips to TikTok, Reels, Facebook Reels, plus other languages. Adapters are already built but gated. |
| 16 | Growth loops and revenue diversification | M | Sponsorship (Phase 9), owned audience (site, newsletter, apps, printables), measured with Google Analytics. |

Phase 9 (sponsorship) can start any time a channel passes its sponsor-readiness score; it does not block the others.

## Why this order

1. **Rights first.** Clipping other people's content is the biggest legal and policy risk in the plan. YouTube's reused-content and inauthentic-content rules can remove a channel from monetization even when the clips are edited. So the clip engine is proven on our own videos (Phase 11) before it touches anyone else's (Phase 13), and Phase 13 only accepts sources recorded in a rights registry (Phase 10).
2. **Kids before podcasts.** It looks like the odd one out, but it is the safer build: all content is generated from word lists and templates, so there is no third-party footage, and the Blender styles and word-highlight subtitles already exist. Its cost is compliance work, not engineering.
3. **Live last.** Live clipping needs everything else (detection, reframing, captions, review) to run in minutes instead of hours, on a box with 5 CPU cores.
4. **Data from day one.** Trend and analytics collection starts in Phase 10 and runs always-on, so every later phase has history to learn from (the pull-based pattern the pipeline already uses).

## Phase 0: close the open gates (do these now)

- Pass the **YouTube API audit** (Phase 6 todo). Until then uploads are forced private and none of the new lines can publish.
- Finish reviewing the first batch of real videos and let the learning loop settle (Phase 7 "first real analytics").
- Ask for more **YouTube API quota** before clip volume starts. Clipping 10 to 30 Shorts a day plus trend collection will not fit the default 10,000 units/day (`search.list` alone costs 100 units).
- Decide the new channels' names, brand accounts and niches (decision list at the end).

## Phase 10: rights registry, trend radar, data connectors

Goal: one place that knows what we are allowed to use and what is trending, for all channels old and new.

**Rights registry (build first).** A table of sources, each with a license type and proof:
- `own`: our own FPHouse long-form videos.
- `permission`: a creator or podcaster who agreed in writing (email or contract stored with the source). Many creators run official clipper programs; those terms are recorded too.
- `open-license`: Creative Commons (CC-BY and similar), public domain, NASA, government hearings, Internet Archive. The exact license text and attribution line are stored.
- `blocked`: anything else. The pipeline refuses to ingest it.
Every clip stores its source id, timestamps, license and attribution line, and the description includes the credit. A takedown or Content ID claim marks the source `blocked` and pauses its clips.

**Trend radar.** A new always-on research stage that fills a `trends` pool the way topic research fills topics. Sources, in the order to build them:

| Source | What it tells us | Access | Notes |
|---|---|---|---|
| YouTube Data API: `videos.list chart=mostPopular` per region and category | What is popular right now | API key, 1 unit per call | Cheap. Run per country we care about. |
| YouTube search by `viewCount`, last 7 days | Niche momentum and competitor outliers | API key, 100 units per search | Budget it; cache results. |
| Our own YouTube Analytics (retention, traffic source, audience) | What works for us | Built (Phase 7) | The strongest signal. Add per-clip retention. |
| YouTube comments with timestamps | Where viewers say "11:42 is gold" | `commentThreads.list`, 1 unit | Free moment-detection signal for Phase 11 and 13. |
| Google Trends | Rising searches and breakouts | Trends API is alpha by application; the public "Trending now" RSS may also work | Verify terms; do not scrape. |
| Google Analytics 4 (Data API) | Visits, sources, conversions on **our own web properties** | Free | GA4 does not see YouTube watch time. It matters from Phase 16 (site, newsletter, printables) and for UTM-tagged links in descriptions. |
| Google Search Console | Which searches reach our site | Free | Same: for owned web content. |
| Meta Graph API: Page and Instagram insights | Our Facebook and Instagram performance | Needs app review | Needed in Phase 15. CrowdTangle is gone; Meta Content Library is for approved researchers only. |
| TikTok Creative Center (trending hashtags, songs, creators) | What is rising on TikTok | Public web pages, no official API | Read manually or sparingly; verify terms. TikTok's Research API is limited to approved researchers. |
| Reddit (Data API), Hacker News, Wikipedia pageviews | Topic spikes and audience interest | Free; Reddit needs terms check | Wikipedia pageviews are already live. |
| Podcast Index API, Apple and Spotify podcast charts | Which podcasts and episodes are rising | Podcast Index free; charts by page | Candidate sources for Phase 13 (permission still needed). |
| Twitch and Kick APIs (top streams, clips, categories) | Who is live and which moments are hot | Twitch API free | Candidate sources for Phase 14. |
| App store top charts (Education and Kids categories) | What kids' apps and topics are rising | Public RSS | Phase 12 topic ideas. |
| Paid tools (vidIQ, TubeBuddy, Social Blade, Exploding Topics) | Competitor and keyword detail | Subscription | Optional; only if free data is not enough. |

**Dashboard.** A Trends tab on Overview: what the radar found, which of it matches an active or planned channel, and what we have already used.

Exit: the registry rejects an unlicensed source in a test; the radar fills the pool for 7 days without exceeding the YouTube quota; the Trends tab shows real data.

## Phase 11: clip engine on our own long-form

Goal: turn each 6 to 12 minute FPHouse video into 3 to 6 Shorts that act as a funnel back to it. No rights risk, so it is the safe place to get the hard parts right.

Build, in order:
1. **Moment finder.** Whisper transcript (already built) split into candidate windows of 20 to 60 seconds. Each window is scored on:
   - hook strength in the first 3 seconds (reuses the hook scoring from the video-quality overhaul),
   - stands alone without context,
   - emotion, surprise, a number, a contrast or a claim,
   - audio energy peaks,
   - retention curve of the parent video (the parts people re-watch),
   - timestamped comments and, later, live chat.
   The local LLM ranks windows; an optional Claude pass is a paid switch like the script one.
2. **Reframe.** Crop 16:9 to 9:16. For our own videos the scenes are known, so no face tracking is needed yet. Face and active-speaker tracking arrives in Phase 13.
3. **Animated layer.** Reuse the word-by-word subtitles, the Blender motion layer (hook words, count-ups, callouts, transitions, camera moves) and the sound module. Add: progress bar, a title card for the first 1.5 seconds, an end card pointing to the full video, zoom punch-ins on emphasized words.
4. **Metadata.** Title and hashtags per clip, a pinned comment and the parent video link in the description.
5. **Review and publish** through the existing bot review, approval and schedule path. Clips are a new production type (`clip`) so QA, the bandit and analytics treat them separately from full videos.

Exit: 20 clips published from 5 parent videos; clip retention and views-to-parent click-through measured; the learning loop uses them.

## Phase 12: kids learning channels

Goal: one or more channels of learning content for young children: alphabet, phonics, reading words, numbers, colors, shapes, animals, and nursery rhymes. Built from templates and word lists, so it scales without third-party footage.

**Content lines (pick two to pilot):**
- **Alphabet and phonics:** one letter per video, its sound, example words with animated pictures; a Letters and Sounds style progression.
- **How to read:** sight-word lists (public Dolch and Fry lists), CVC words (cat, sun), blending sounds, with the word highlighted as it is read. This is the existing karaoke subtitle engine pointed at a new job.
- **Nursery rhymes and songs:** traditional rhymes whose words are public domain. We make our own arrangement and recording; we never reuse someone else's recording or animation.
- **Counting, colors, shapes, days and months, animal sounds, the body, simple math facts.**
- **Bedtime stories and lullabies** (calm, slow, long runtime).
- **Other languages:** the same lessons in Tagalog, Spanish and others (Phase 15).

**What must be built:**
- A **curriculum table**: ordered lessons with word lists, so topics come from a syllabus instead of trend scraping, with the radar only choosing which lessons to boost.
- **Kids styles** in `styles/`: bright, slow, large type, no flashing, no scary imagery. Reuses the Blender renderer on the Mac.
- **Voice and music:** Kokoro speaks but does not sing. Options to evaluate in the first sprint: synthesized melodies (MIDI plus a soundfont) with spoken or chanted lyrics, or a licensed music-generation service. Output must be our own or fully licensed.
- **Kids QA gate** on top of the usual QA: reading speed slower than the adult limit, no violence or ads for adult products, no misspelled words (checked against the word list), no real brand marks, and **always human review**. The review bot may not auto-approve kids videos.
- **Compliance:** every kids video is set "made for kids". That is a legal setting (COPPA), it removes comments and personalized ads, and it lowers revenue per view. Do not toggle it to get more reach. AI disclosure is set. Check the live YouTube kids policy and the YouTube Kids app program before launch.

**Revenue honesty:** made-for-kids views earn little ad revenue. The plan is volume plus owned products: printable worksheets and flashcards, a small learning site (measured with Google Analytics), music on streaming services, and sponsorships from kids brands later (Phase 16).

**Trend data for kids:** Google Trends per country for rhyme and phonics terms, YouTube charts for the kids category, app store education charts, school-calendar timing (back to school, holidays), and our own retention (kids videos live or die on completion rate).

Exit: 30 kids videos reviewed by a human with a rejection rate under 10%; zero policy flags; first retention and subscriber data per lesson type; a decision on which line to scale.

## Phase 13: podcast and long-form clipping channels

Goal: clip channels for podcasts and long interviews, with the best moments animated and captioned, running as their own channels.

**Sources, in order of safety:**
1. Podcasters who join our clipper program or already run an official one (permission recorded).
2. Open-license talks and hearings (CC-BY, public domain, government).
3. Anything else needs written permission first. Nothing is ingested by default.

**What is new beyond Phase 11:**
- **Ingestion** from the YouTube video id or the RSS enclosure with a source record from the registry; transcription of 1 to 3 hour episodes (faster-whisper on emeruth is slow for that length; plan to run it on the Mac and benchmark both).
- **Speaker handling:** diarization (who is speaking) to avoid cutting mid-sentence and to pick the active speaker.
- **Smart reframe:** face detection with a light model (CPU is enough at a few frames per second), follow the active speaker, split screen for two-person podcasts, fall back to a blurred background when no face is found.
- **Better moment ranking** that also uses: topic trend match from the radar, controversy or surprise (with a sensitivity filter), complete-thought boundaries, and duplicate-moment detection across episodes of the same show.
- **Channel strategy:** one channel per show or per theme (business, true crime, sports, comedy, science), with its own persona, style and bandit, like today's channels.
- **Attribution and credit** in every title card and description, and a one-click takedown that pauses a source.
- **Revenue note:** some clipper programs pay per view; those terms are recorded and tracked next to YouTube revenue.

Exit: 3 shows onboarded with permission, 50 clips published, the transcript-to-publish time under 2 hours per episode on the Mac, and no source flagged.

## Phase 14: live stream clips

Goal: clips of an ongoing live stream, published while it is still on or within minutes of key moments.

Only for streams we have permission to clip, or open-license streams. Components:
- **Capture:** record the HLS stream into a rolling 15 minute buffer (ffmpeg, no re-encode). Buffers are deleted unless a moment is saved.
- **Live signals:** chat message rate and emote spikes (Twitch and YouTube live chat), audio loudness spikes and laughter, viewer-count jumps, and a short rolling transcript.
- **Candidate clip:** when the score crosses a threshold, cut the 20 to 45 seconds around it, reframe, caption and queue it for review.
- **Fast lane:** a separate queue and render slot on the Mac so a live clip does not wait behind 40 normal jobs. Target: moment to review-ready in under 5 minutes.
- **Human in the loop:** a Telegram message with the clip for a one-tap approve while the moment is still fresh; auto-approve only on channels with a long clean record.
- **Fallback:** if live is too heavy for emeruth, the Mac does capture and scoring and only the finished clip crosses the tailnet.

Risks: stream terms of service, Content ID on streamed music (the clip gets muted or claimed), takedowns of clips of a stream the streamer later regrets, and CPU load. Start with one friendly streamer.

Exit: 10 live clips published within 15 minutes of the moment, with a measured approve rate and view comparison against delayed clips.

## Phase 15: multi-platform and localization

- Turn on the gated **TikTok, Instagram Reels and Facebook Reels** adapters once the Content Posting audit and Meta app review pass (see [API_INTEGRATIONS.md](API_INTEGRATIONS.md)). Reels need a public URL Meta can fetch, so add a short-lived signed URL or the resumable upload flow.
- Per-platform edits: caption safe zones, length, hook, hashtags, and platform sounds trend where legal.
- **Localization:** translate scripts and captions, speak with a multilingual voice, and use YouTube's multi-language audio and titles. Highest value for the kids lines and for evergreen long-form.
- **Platform analytics** from each API feeds the same portfolio verdicts.

## Phase 16: growth loops and revenue diversification

- **Sponsorship** (Phase 9): sponsor-readiness score, brand matching, outreach drafts.
- **Owned audience:** a site and newsletter, with Google Analytics and Search Console measuring which videos send visitors and which pages convert.
- **Digital products:** printable worksheets and flashcards for kids, show notes and transcripts as blog pages for clip channels (also helps search).
- **Affiliate and merch** where the niche fits.
- **Series and playlists, end screens, pinned comments and community posts** generated automatically.
- **Evergreen refresh:** re-clip and re-title the oldest top performers.
- **Comment assistant:** draft replies for approval (never auto-post).
- **Thumbnail and title tests** using the platform's native test feature when it is available through the API; otherwise sequential tests tracked by us.

## More ideas, not scheduled

- Audiograms and quote cards for podcast clips; "best of the week" compilations of our own clips.
- Reaction-free commentary clips (we add voiceover and analysis on permitted footage, which keeps the transformation clear).
- Short courses made from kids lessons (a 20 lesson phonics series as a playlist with a printable workbook).
- Trend-jacking lane: a news or meme moment becomes a clip within an hour, with a stricter review.
- A creator portal: podcasters sign up, grant permission, see their clips and earnings.
- Sound-off optimization: captions-first edits for Facebook and Instagram feeds.
- Competitor watch: outlier detection on rival clip channels to learn formats (not copy their clips).
- Voice cloning of licensed voices or avatars for kids hosts (only with a license and disclosure).

## Cross-cutting rules for every new phase

- **Variation:** YouTube's inauthentic-content rule applies to clips and kids videos too. Every clip gets its own hook, title card and edit; every channel keeps its own style and persona. Do not ship template-identical output.
- **Human review stays** for anything third-party or for kids; the bot may only auto-approve clips from our own sources on channels with a clean record.
- **Capacity:** emeruth makes about 7 Shorts an hour, and clips skip TTS and script, which should be cheaper, but reframing and long transcription are not. The Mac takes the heavy steps; benchmark before promising volume.
- **Cost:** the local LLM stays the default. Paid AI (moment ranking with Claude, music generation) is a per-channel switch with a tracked monthly cap in `ai_usage`.
- **Privacy:** none of the owner's data goes into trend collectors or third-party APIs.
- **No dashes** in any script, subtitle or on-screen text the system makes.

## Decisions needed from you

1. Approve the order above, or move kids ahead of the podcast line (it is the safer first new channel).
2. Which kids lines to pilot first (recommended: alphabet and phonics, plus how-to-read), and which language first.
3. Which podcasters or streamers can be asked for permission (a list of 5 to 10 names starts Phase 13 and 14).
4. Whether to pay for a trends tool and for Claude-based moment ranking, and the monthly cap.
5. New channel accounts: names and which Google brand accounts to use.
6. Whether Facebook and Instagram accounts exist yet (Phase 15 needs professional accounts).

## Risks in one table

| Risk | Phases | Mitigation |
|---|---|---|
| Reused-content and inauthentic-content enforcement | 11, 13, 14 | Rights registry, real edit per clip, permission-only sources, human review |
| Copyright claims and takedowns | 13, 14 | Pause-on-claim, permission records, open-license sources first |
| Kids policy (made for kids, COPPA, AI content rules) | 12 | Always human review, strict QA, owner reads the live policy before launch |
| Low kids revenue per view | 12, 16 | Owned products, music, sponsors, volume |
| Private-only uploads until audit | all | Pass the YouTube audit first |
| YouTube quota | 10, 11, 13 | Request an increase; cache; budget table |
| CPU limits on emeruth | 13, 14 | Offload to the Mac; fast lane; benchmark first |
| Platform API changes | 10, 15 | "Verify first" step per phase; keep adapters gated |
