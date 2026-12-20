# Roadmap V2: Automated Edutainment & Trending Formula Engine (2026-12-17)

## North Star

- **Vision:** Produce quality videos with the right trending formula, fully automated.
- **Mission:** Create quality content that is not just entertaining, but genuinely educational.

Phases 1 to 8 (the V1 foundation: discovery, core queue, research, script/voice/subtitles, rendering, publishing, analytics, autonomous ops) and the December 2026 studio upgrades (Mac Blender + Claude scene design, curated upload studio, TikTok/Instagram adapters, video quality overhaul) are **built and running** (see [ARCHITECTURE.md](ARCHITECTURE.md) and [SYSTEM_ASSESSMENT.md](SYSTEM_ASSESSMENT.md)).

This roadmap replaces the 2026-12-15 draft (which expanded into third-party podcast clipping, live-stream clips, and kids nursery rhymes) and refocuses **Phases 9 to 14** squarely on our Vision and Mission: turning FPHouse into a self-improving, fully automated **edutainment studio** powered by measurable trending formulas. No code changes were made when writing this roadmap.

## The short version

Build in this order. Each phase removes a concrete bottleneck identified in [SYSTEM_ASSESSMENT.md](SYSTEM_ASSESSMENT.md).

| Phase | Name | Size | Goal |
|---|---|---|---|
| **0** | **Unblock & Activate Built Quality** | S | **DONE (2026-12-17).** Public YouTube uploads live across CH01–CH06, real CC0 SFX + owned mood music library deployed on `emeruth`, and `script_revision` + `style_arms` enabled. |
| **9** | **Trending Formula Engine** | M | Move from Wikipedia-first topics to a multi-signal Trend Radar + Outlier/Formula Extractor + versioned `formulas` registry competing in the bandit. |
| **10** | **Edutainment Craft Upgrade** | M | Upgrade scripts, visuals, and audio so every video both hooks/entertains and teaches a clear, verifiable concept (diagrams/charts/timelines, mood-matched audio, TTS speech polish). |
| **11** | **Multimodal Autonomous QA & Self-Correction** | M | Give the review bot eyes and ears (keyframe + audio inspection), wire targeted single-stage auto-revision, and introduce graduated channel autonomy with circuit-breakers. |
| **12** | **Automated Long-Form & Own-Content Shorts Funnel** | L | Build automated 16:9 educational explainers (5–10 min) and an own-content clip engine that turns each episode into 3–6 Shorts with zero rights risk. |
| **13** | **Multi-Platform Distribution & Cross-Platform Learning** | M | Activate TikTok and Instagram Reels after platform audits, add platform-native adaptation, ingest cross-platform analytics into the Formula Bandit, and localize winning evergreen episodes. |
| **14** | **Compounding Growth Loops, Educational Assets & Sponsorships** | M | Progressive learning playlists, evergreen refreshes, brand sponsorships (former Phase 9), and companion educational assets (site, newsletter, study guides) measured with GA4/GSC. |

## Why this order

1. **Public data before optimization (Phase 0).** While YouTube uploads are forced private, retention curves and CTR signals are artificially starved. Passing the audit and turning on the quality switches already in code unlocks real audience feedback immediately.
2. **Formula before scale (Phase 9 → 10).** Scaling volume without a winning trending formula and strong edutainment craft only produces forgettable Shorts (and risks YouTube's inauthentic-content enforcement). First discover *what* is breaking out and *why* (Phase 9), then raise the storytelling, visual, and audio floor to execute those formulas well (Phase 10).
3. **True full automation needs visual/audio QA (Phase 11).** A text-only review bot cannot safely approve rendered videos at scale. Adding multimodal frame/audio inspection plus surgical auto-revision closes the loop so humans shift from per-video gatekeeping to portfolio-level oversight.
4. **Long-form economics + own-content funnel (Phase 12).** Educational long-form pays 10–50x more per thousand views than Shorts and better serves deep learning. Cutting Shorts from our own long-form videos builds a zero-rights-risk discovery funnel without third-party copyright exposure.
5. **Multiply proven winners (Phase 13 → 14).** Only distribute across platforms, localize into new languages, and sell sponsorships once the core automated edutainment formula is proven on real retention and watch time.

---

## Phase 0: Unblock & Activate Built Quality — COMPLETE (2026-12-17)

Goal: Remove operational locks and turn on the quality features that already exist in code.

- [x] **Public YouTube uploads & analytics:** Verified live public YouTube uploads and 0%-error Analytics API snapshots (24h/48h/7d retention curves collecting). *(YouTube Data API quota bump intentionally deferred — Phase 9 will use alternative trend data sources.)*
- [x] **Channel readiness (CH01–CH06):** All 6 active channels (`CH01`–`CH05` + `CH06` Ask Agy) connected to enabled YouTube accounts on `/accounts`, distinct styles/voices/angles live, Wikimedia UA default deployed, steady in-flight caps (`2` base, `+2` dynamic boost when Mac renderer is online).
- [x] **Built quality switches activated:** Enabled `script_revision: true` (5-part arc + claim citations with local 4B fact compaction) and `style_arms: true` (registered visual styles competing in the bandit while respecting `lock_style` channels like `CH06`) in `settings.content` on `emeruth`.
- [x] **Real audio library deployed:** Populated `/work/library/music` on `emeruth` with 6 studio-mastered owned stereo mood tracks (`curious/`, `tense/`, `warm/`, `upbeat/` + defaults) and `/work/library/sfx/crisp/` + `sfx/manifest.json` with 11 verified Kenney CC0-1.0 SFX (`impact`, `whoosh`, `pop`, `click`, `riser`).

**Exit criteria:** Public YouTube uploads verified across active channels; first 30+ public videos with 7-day retention curves; zero placeholder 2-chord synth audio on active channels; baseline retention and approval metrics recorded.

---

## Phase 9: Trending Formula Engine (Topic × Packaging × Outlier Intelligence)

Goal: Continuously discover what is rising *and* codify the exact structural formulas driving educational breakout videos, so production runs on evidence rather than guesswork.

### Components

1. **Multi-Signal Trend Radar (`trends` pool):**
   - Pull rising signals into a shared `trends` pool on a strict quota budget:
     - YouTube Data API: `videos.list chart=mostPopular` per region/category (1 unit) and budgeted niche velocity searches (`search.list`, cached).
     - Google Trends (official alpha API if approved, or compliant public trending RSS — never scrape against terms).
     - High-signal educational & curiosity feeds: Wikipedia pageview acceleration (already live), Hacker News, Reddit educational communities (terms-checked), arXiv / NASA / Smithsonian / science & history RSS.
   - **Decouple timely topics from mandatory Wikipedia matches:** Allow breaking educational topics backed by >=2 trusted primary/secondary sources (`.gov`, `.edu`, NASA, Britannica, Smithsonian, reputable journalism) to enter production within hours rather than waiting for a Wikipedia spike.
2. **Educational Outlier & Formula Extractor:**
   - Monitor benchmark educational channels (within YouTube quota) to detect **outliers** — videos earning >=3x–5x their channel's median views.
   - Analyze *structural patterns* only (never copy scripts or footage):
     - Hook archetype (curiosity gap, myth-bust, scale shock, countdown, counter-intuitive consequence).
     - Narrative pacing (scene/beat cadence, tension → turn → reveal timing).
     - Title & thumbnail packaging pattern (numeric anchor, contrast framing, mystery object).
     - Visual format (diagram breakdown, scale comparison, timeline, stick-figure explainer, 3D cutaway).
   - Feed reference outliers through the existing sandboxed `style_from_reference` analyzer (where permitted) to quantify shot length, motion density, and palette contrast.
3. **Versioned Formula Registry (`formulas`):**
   - Define a **Trending Formula** as a structured bundle: `{topic_archetype, hook_pattern, narrative_arc, pacing_target, visual_style, title_pattern, audio_mood}`.
   - Plug `formula_id` into the Thompson-sampling bandit (`learning.py`) so complete formulas — not just isolated parameters — compete per channel and transfer winning patterns across channels at fractional weight.
4. **Trends & Formulas Dashboard Tab:**
   - Show rising topics, matched formula, why it scored high, and live formula win rates (hook retention, average % viewed, views percentile).

**Exit criteria:** Trend radar fills the pool for 7 consecutive days within API quotas; >=5 distinct edutainment formulas registered and competing in the bandit; measurable lift in 10% `hook_retention` vs. Phase 0 baseline.

---

## Phase 10: Edutainment Craft Upgrade (Storytelling, Visual Clarity & Audio Polish)

Goal: Make every automated video genuinely fun to watch *and* genuinely worth learning from — eliminating "AI trivia summary" flatness.

### Components

1. **Edutainment Script & Fact Architecture:**
   - Enforce a **dual-value rubric** in script generation and QA:
     - *Entertainment craft:* 3-second curiosity hook, mid-video re-hook / pattern interrupt around 40–50% elapsed, clear tension-to-payoff arc, tight spoken rhythm (no filler, no meta narration).
     - *Educational depth:* Every script must state and prove **one concrete mental model, mechanism, or takeaway** (not a random list of dates), backed by verified multi-source citations.
   - **Spoken-English / TTS Normalization pass:** Automatically rewrite awkward print notation before Kokoro TTS (e.g., `"173.02 AU"` → `"173 astronomical units"`, clean acronym spacing, natural year/unit phrasing) while keeping crisp on-screen callouts for exact numbers.
   - **Model routing by quality ROI:** Benchmark upgraded local models (as hardware allows) vs. selective Claude calls for hook/story polish, strictly capped and tracked in `ai_usage`.
2. **Educational Visual Storytelling (Mac Blender + Data Graphics):**
   - Extend `worker/mac/scene_design.py` and `blender_scenes.py` beyond basic 5-primitive compositions with reusable **educational visual primitives**:
     - Animated comparison bars, scale comparisons, timelines, step-by-step flow diagrams, and clean map/route callouts.
     - Intentional camera storytelling (push-ins on reveals, pan across timelines, split comparisons).
   - **Licensed / Public-Domain Visual Anchors (optional per niche):** Support verified public-domain / CC0 imagery (Wikimedia Commons, NASA media API, Library of Congress) with automatic license & attribution recording for history and science topics where real artifacts elevate educational credibility.
3. **Mood-Matched Music & Real SFX Library:**
   - Wire `sfx/manifest.json` (and NAS `SFX_LIBRARY_DIR`) directly into `sound.py` and `render_worker.py` so real CC0/licensed whooshes, risers, pops, and hits replace synthesized beeps.
   - Tag licensed music tracks by mood (`wonder`, `tension`, `upbeat_curiosity`, `documentary`, `discovery`) and match track mood to the script's formula automatically.
4. **Consistent Curated Studio Parity:**
   - Keep the curated talking-head and script-upload workflows (`CURATED.md`) sharing the exact same style, caption, and licensed SFX/music engine.

**Exit criteria:** Blind quality audit on 20 consecutive automated videos scores >=80% on both "engaging/entertaining" and "learned a clear concept"; zero TTS pronunciation slips or placeholder synth audio; average % viewed rises over Phase 9 baseline.

---

## Phase 11: Multimodal Autonomous QA & Self-Correcting Review

Goal: Close the gap between "automated pipeline with human bottleneck" and **true full automation with high quality**.

### Components

1. **Vision + Audio Inspection for Review Bot:**
   - Extract key rendered frames per video (opening hook frame, every scene midpoint, densest caption frame, final frame) plus audio diagnostics (silence gaps, speech rate variance, voice-to-music SNR).
   - Run a vision-capable QA pass (local multimodal model on Mac or budgeted API) checking:
     - Visual-to-narration alignment (does the Blender scene actually depict what is being spoken?).
     - Readability & composition (no overlapping/clipped captions, no broken/obscured 3D geometry, mobile safe-zone compliance).
     - Educational visual clarity (numbers/callouts legible and accurate).
2. **Targeted Auto-Revision Loop (Self-Correcting Quality):**
   - Replace blunt reject-and-restart with **surgical self-correction** wired into `revise.py`:
     - Weak hook or flat takeaway → re-run `script` only.
     - Unclear/glitchy Blender scene → re-run `scene_design` + `render` only.
     - Caption clipping/timing error → re-run `subtitles` + `render` only.
     - Audio/pronunciation slip → re-run `tts` + `subtitles` + `render` only.
   - Cap auto-revisions per video (e.g., 2 surgical passes) before dropping to `failed` or escalating to human review.
3. **Graduated Autonomy & Safety Circuit-Breakers:**
   - Per-channel autonomy tiers configurable on the dashboard:
     - `Tier 1 (Supervised)`: Human approves every video (default for new channels/formulas).
     - `Tier 2 (Spot-Check)`: Multimodal bot auto-approves high-confidence passes; human reviews edge cases + random 10% audit sample.
     - `Tier 3 (Autonomous)`: End-to-end automated publish with weekly human digest.
   - **Automatic circuit-breakers:** Pause autonomous publishing and alert Telegram immediately if 7-day retention drops >20% below rolling median, multimodal QA rejection rate spikes, or any platform strike/policy warning appears.

**Exit criteria:** Multimodal QA catches >=90% of visual/audio defects flagged in parallel human spot-checks; >=70% of videos on a Tier 2/3 channel publish end-to-end with zero human intervention while matching or beating human-reviewed retention.

---

## Phase 11.5: 24/7 Server-First Quality, Round-Robin CLI Bridge & Reference Cloning

Goal: Ensure `emeruth` produces high-quality videos 24/7 even when the MacBook is offline, while keeping the MacBook as an optional 3D Blender boost.

### Implemented Components
1. **Round-Robin `claude` / `agy` CLI Bridge + Zero-Token Local Fallback (`scripts/claude_cli.py`, `scripts/cli_bridge.py`, `backend/worker/llm.py`):**
   - `claude_cli.py` defaults to `LLM_CLI_ORDER=roundrobin` (alternating `claude -p` and `agy -p` per call with automatic rate-limit cooldown failover).
   - Host-side `cli_bridge.py` on `emeruth` (`10.251.30.1:8765`, `WORKER_TOKEN` auth) lets the Dockerized worker use `emeruth`'s logged-in `claude` and `agy` subscriptions for `script_revision`, `storyboard_edit`, `style_draft`, and `motion_2d` decisions, automatically falling back to local `llama.cpp` (Qwen3 4B) if both subscriptions hit limits so production never stalls.
2. **`rea-video`-Style Reference Cloning (`scripts/style_from_reference.py`, `backend/worker/styles_api.py`):**
   - `sandbox` extracts a per-shot timeline (`shots_detail`) and `reference/VIDEO.md` blueprint (numbers and structural tags only; media is deleted immediately).
   - `draft_style()` calls `claude`/`agy` (with deterministic `style_json()` fallback) to fill pacing, WPM, look, transitions, camera moves, text animations, VFX, SFX pack, voice speed, and `SKILL.md` summary.
3. **2.5D Directed Motion on `emeruth` + `shot-director` Rules (`backend/worker/render.py`, `worker/mac/scene_design.py`):**
   - `render.footage_filter()` upgrades non-Blender `emeruth` renders with continuous Ken Burns camera motion (`push-in`, `pan-right`, `pull-out`, `pan-left`) and vignette/contrast polish.
   - `scene_design.py` incorporates `AustinZ21/cinematic-skills` `shot-director` camera motivation and depth-layering rules for when the Mac Blender worker is online.

---

## Phase 12: Automated Long-Form Educational Engine & Own-Content Shorts Funnel

Goal: Unlock high-RPM educational monetization, YPP watch-hour eligibility, and deeper teaching — using Shorts as an automated discovery funnel back to our own long-form episodes.

### Components

1. **Automated 16:9 Long-Form Pipeline (5–10 minutes):**
   - Extend automated `start_production` / `script` / `storyboard` / `render` beyond `short-9x16` to support `long-16x9` on proven winning topics and formulas.
   - Multi-chapter educational structure: Compelling 20-second cold open → 3 to 5 visual chapters (each with a clear question, mental model, and Blender/diagram visual sequence) → synthesis takeaway.
   - Automated chapter timestamps in the description and high-CTR thumbnail generation (custom focal visual + <=4-word contrast title, tested against safe zones).
   - Scheduled on the Mac renderer with chunked per-chapter rendering so a failure in Chapter 4 does not re-render Chapters 1–3.
2. **Own-Content Clip Engine (Zero Rights Risk):**
   - Automatically analyze each finished FPHouse long-form episode (Whisper word timings + script beats + audio energy + YouTube retention peaks) to extract **3 to 6 standalone 9:16 Shorts**.
   - Reframe 16:9 Blender/diagram scenes natively to 9:16 (no awkward center-crop of talking heads), add a fresh 3-second hook card, animated karaoke captions, progress bar, and an end-card + pinned comment funneling viewers to the full episode.
   - Track Shorts-to-long-form click-through and parent watch-time lift in `analytics.py`.
3. **Automated Packaging Iteration:**
   - Generate 3 title + thumbnail pairs per long-form episode; run sequential or native YouTube A/B tests and let the Formula Bandit learn winning packaging archetypes.

**Status (2026-12-20): built, audited, and unit-tested; not deployed, episodes off by default.** Unit and Mac chapter/composite tests pass (real-LLM and YouTube live runs still pending deployment). Three things differ from the plan:
- **By hand in YouTube Studio:** pinning the comment and setting each Short's related video link. Our API permissions cannot do either. The review page shows the text, and YouTube only counts click-through from that link.
- **Thumbnail tests run one after another** and change the picture only, not the title. Studio's own Test & Compare gives a fairer split.
- **Switch on** after deploying: `UPDATE settings SET value = jsonb_set(value,'{long,enabled}','true') WHERE key='content';` (channels, pace and length are in the same `long` object).

**Exit criteria:** Automated pipeline produces >=10 publishable 5–10 min educational videos end-to-end; each spawns 3+ standalone Shorts; Shorts-to-parent traffic and watch-hour growth measured in Overview.

---

## Phase 13: Multi-Platform Distribution & Cross-Platform Formula Learning

Goal: Multiply the reach of every winning educational video across platforms and languages without multiplying manual work.

### Components

1. **Activate Built Platform Adapters:**
   - Complete TikTok Content Posting API audit and Meta Instagram app review (`instagram_business_content_publish`), then switch on the already-built `TikTok` and `Instagram` adapters in `publishing.py` / `accounts.py`.
   - Implement the remaining **Facebook Reels** adapter once Meta review covers it.
2. **Platform-Native Adaptation:**
   - Automatically tailor safe zones (TikTok right-hand rail vs. Reels bottom bar vs. Shorts UI), captions/hashtags (extending `captions.py`), length caps, and posting windows per platform.
   - Keep each platform's uploads independent so one platform's outage or rate limit never blocks the others.
3. **Unified Cross-Platform Analytics:**
   - Extend `analytics.py` to collect TikTok and Instagram performance snapshots (views, completion/watch time, likes/shares/saves) alongside YouTube, stored under platform-native keys and normalized into percentile scores for the **Formula Bandit**.
4. **Educational Localization (Winning Evergreen Only):**
   - Automatically translate scripts and captions of top-quartile evergreen videos, generate multilingual TTS narration, and publish via YouTube multi-language audio/titles or dedicated regional channels (e.g., Spanish, Tagalog).

**Exit criteria:** Winning automated videos distribute cleanly across YouTube, TikTok, and Instagram with platform-native framing and captions; cross-platform metrics visible on Overview and feeding formula scores.

---

## Phase 14: Compounding Growth Loops, Educational Assets & Sponsorships

Goal: Convert high-trust educational channels into a durable, diversified media business beyond ad revenue.

### Components

1. **Educational Series & Audience Loops:**
   - Automatically group related episodes into progressive learning playlists/series, generate end-screen recommendations, pinned discussion questions, and community posts.
   - **Evergreen Formula Refresh:** Automatically spot top-performing older topics and produce updated deep-dives, Part 2 sequels, or re-hooked Shorts.
   - **Comment Assistant:** Summarize viewer questions from comments (feeding new topic ideas back into Phase 9!) and draft helpful educational replies for human approval (never auto-posted).
2. **Brand Sponsorships (formerly Phase 9):**
   - Compute a **sponsor-readiness score** per channel from real 7-day/28-day views, retention, and niche fit.
   - Research aligned educational/tool/productivity sponsors, draft outreach emails and integrated sponsor-read scripts for owner approval, and track deal revenue beside estimated ad revenue.
3. **Owned Educational Products & Web Analytics:**
   - Companion web pages, newsletter digests, and downloadable study guides / cheat-sheets for top educational series, measured via **Google Analytics 4** and **Google Search Console** (with UTM-tagged description links).
   - Curated affiliate links where genuinely relevant to the educational topic (e.g., books, learning tools).

**Exit criteria:** >=2 channels classified `GROW`; viewer-question loop feeding Phase 9 research; at least one non-AdSense revenue stream (sponsorships, affiliates, or owned study assets) live and tracked on Overview.

---

## Deferred / Optional Future Tracks (Evaluated, Not in Core V2)

These ideas from the 2026-12-15 roadmap are intentionally moved out of the main path so engineering stays focused on automated edutainment quality:

| Idea | Why deferred | When to revisit |
|---|---|---|
| **Kids learning channels** (alphabet, phonics, nursery rhymes, counting) | Strong educational value, but COPPA made-for-kids rules disable comments/personalized ads (very low ad RPM), prohibit automated bot approval (conflicts with full-automation vision), and require singing/music production. | Separate **Phase 15+ track** only after core adult/general edutainment channels are profitable and automated. |
| **Third-party podcast clipping channels** | High YouTube reused-content / inauthentic-content demonetization risk, manual creator-permission overhead, and lower original educational craft. | Only if an established educational podcaster initiates a direct licensed partnership. (Clipping **our own** long-form videos is built in Phase 12 with zero rights risk.) |
| **Live-stream clipping** | Pure real-time hype/entertainment chasing, highest Content ID/takedown risk, heavy real-time CPU load, weak fit with educational mission. | Parked indefinitely. |

---

## Cross-cutting rules for every phase

- **Originality & Anti-Slop:** Every video must pass variation, factual grounding, and educational takeaway standards. Never ship template-identical content.
- **Fact Integrity:** Claims and numbers remain traceable to verified sources; second-source checking expands as we move beyond Wikipedia.
- **Cost Control:** Local compute (emeruth + Mac) remains the default; paid API calls (Claude, multimodal vision, music) stay behind per-channel switches with tracked monthly caps in `ai_usage`.
- **Clean Typography:** No em dashes or en dashes in any script, subtitle, or on-screen text.
- **Privacy & Security:** No secrets in git or the Obsidian vault; untrusted media stays isolated in the `sandbox` container.

## Decisions needed from the owner

1. **Approve V2 Roadmap focus** (Phases 0, 9–14 above, moving kids to a later track and parking third-party podcast/live clipping).
2. **YouTube API audit & quota request:** Confirm status of the Google Cloud API Services audit (the single biggest unlock for Phase 0).
3. **AI budget policy for quality:** Confirm monthly cap (or Mac Claude Code Pro usage rules) for enabling `script_revision`, `edit_decisions`, and Phase 11 multimodal frame QA.
4. **Channel portfolio priority:** Confirm which of CH01–CH05 are the primary pilot channels for Phases 9–12 (recommended: **CH03 Science & Engineering** and **CH04 History & Documentaries** for highest educational/evergreen/RPM fit, plus **CH02 Business** or **CH05 Behaviour** as a fast-testing Shorts+Formula lab).
5. **Wikipedia User-Agent contact:** Choose repo URL or dedicated contact email so research throttling stops.

## Risks in one table

| Risk | Phases | Mitigation |
|---|---|---|
| YouTube "inauthentic content" enforcement | All | Distinct Claude-designed Blender visuals, formula variety, real educational depth, multimodal QA |
| Private-only uploads starving real analytics | 0, 9 | Complete YouTube API audit before scaling volume |
| Multimodal QA false approvals / quality drift | 11 | Graduated autonomy tiers, 10% human spot-check, retention & rejection circuit-breakers |
| Mac availability bottleneck for Blender & long-form | 10, 12 | Per-chapter chunked rendering, clean emeruth fallback policy, benchmark before scaling long-form cadence |
| YouTube Data API quota exhaustion (10k/day default) | 9, 12 | Request quota increase in Phase 0; cache outlier/trend responses; prefer 1-unit endpoints over 100-unit searches |
| Paid AI token creep (scripts, scene design, vision QA) | 0, 10, 11 | Per-channel switches, hard monthly caps in `ai_usage`, local-first defaults |
| Platform API & policy churn (YouTube, TikTok, Meta) | 9, 13 | "Verify first" step per phase; independent platform adapters |
