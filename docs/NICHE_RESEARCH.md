# Niche research, round 1 (desk research)

**Evidence level: secondary sources only.** Quantitative demand and competition scores (YouTube search volumes, top-channel upload cadence, view velocity, Wikipedia pageviews) come in Phase 3, once the YouTube Data API key exists. Nothing below is a revenue forecast. RPM figures are published industry benchmarks with wide spreads, not projections for our channels.

## What the market evidence says

- **Shorts ad revenue is small everywhere.** Published Shorts RPM estimates run about **$0.04–$0.45 per 1,000 views**, with finance, B2B and tech at the top and entertainment at about $0.01–$0.05 ([Influencer Marketing Hub](https://influencermarketinghub.com/youtube-shorts-rpm/), [Kineclip](https://kineclip.com/blog/youtube-rpm-by-niche-faceless/)). 1M Shorts views ≈ $40–$450. Shorts are a **discovery funnel**, not the business.
- **Long-form pays 10–50× more.** AIR Media-Tech's 300-channel sample found Education & Science the highest-paying niche in 2026, median RPM ~$10, against an all-niche median ~$2.30 ([AIR](https://air.io/en/air-data-findings/youtube-monetization-statistics-2026)). Finance $4–$12, tech $4–$10, history ~$5–$12 ([vidIQ](https://vidiq.com/blog/post/youtube-rpm/)). The spread *within* a niche is bigger than the spread between niches.
- **Monetization gate is getting harder.** "Inauthentic content" enforcement (template-identical, mass-produced channels) plus reportedly doubled YPP thresholds from Feb 2027 (8,000 watch hours or 20M Shorts views). A Shorts-only channel would need ~20M views in 90 days to qualify.

**Consequence for strategy:** the production engine must make **long-form 16:9 (6–12 min)** from day one, with Shorts cut from the same research as funnels. That is still one project and one research pass, as the brief requires. Revenue planning should lead with **affiliate and sponsorship** fit, because YPP ad revenue may be 6–12 months away.

## The four hypotheses

Scored 1–5 on the brief's criteria from desk research, mapped to 0–100 as `sum(weight × (score−1)/4)`. Weights from the brief: demand 20, trend momentum 15, competition 15, monetization 15, evergreen 10, originality 10, feasibility 10, reliability 5. Policy risk subtracts 0 / 3 / 5 / 10 (low / low–medium / medium / high). Trend momentum is **not measured yet** and is set to a neutral 3 for all.

| Criterion | CH01 Applied AI & tech | CH02 Business & finance | CH03 Science & engineering | CH04 History & documentaries |
|---|---|---|---|---|
| Audience demand | 5 | 5 | 4 | 4 |
| Trend momentum (not measured) | 3 | 3 | 3 | 3 |
| Competition opportunity | 2 (saturated, fast news cycle) | 2 (saturated, many faceless finance channels) | 3 | 3 |
| Monetization (ads + affiliate + sponsors) | 5 (SaaS affiliates, tool sponsors) | 5 (highest CPMs, brokers and fintech affiliates) | 3 (moderate ads, few affiliates) | 3 (moderate ads, books/audible affiliates) |
| Evergreen | 2 (tools date in months) | 4 (concepts, case studies) | 5 | 5 |
| Originality room | 3 | 3 | 4 (explain-with-diagrams) | 4 (forgotten stories) |
| Production feasibility on CPU | 4 (screens, diagrams) | 4 (charts from public data) | 4 (procedural diagrams) | 3 (needs public-domain imagery, maps) |
| Source reliability | 3 (hype, fast-changing) | 4 (filings, official stats) | 5 (papers, NASA, agencies) | 4 (archives, scholarship) |
| Policy / misinformation risk | medium | **high**: financial-advice rules, YMYL | low | low–medium (sensitive history) |
| Weighted before risk | 64 | 70 | 68 | 64 |
| **Score after risk penalty** | **59** | **60** | **68** | **61** |

On the brief's scale all four land in **55–69, "research further"**. Desk research alone can't clear a niche for production; Phase 3 API data decides.

## Ranked recommendation (pending Phase 3 data)

1. **CH03 Science & engineering: launch.** Most evergreen, most reliable sources, lowest policy risk, and our CPU-only stack is good at diagrams, charts and animated explainers. Weakness: fewer affiliate programs. Mitigate with sponsor fit (educational products) and long-form ads.
2. **CH04 History & documentaries: launch.** Evergreen and story-driven, which suits voice-led faceless video and long-form watch time. Needs a licensed or public-domain image pipeline (Wikimedia Commons, Library of Congress, national archives). Sensitive-topic QA matters.
3. **CH02 Business & finance: launch as education only.** Best money per view, but the most competition and the most rules. Must stay on case studies and how businesses work, with no investment advice, and legal disclaimers enforced by QA.
4. **CH01 Applied AI & tech: hold.** High demand but saturated, and content dates in weeks, so production would run on a news treadmill. Revisit after Phase 3 competitor data, possibly as "how it works" evergreen tech folded into CH03.

**Capacity check:** emeruth can produce roughly 6–10 Shorts or 2–4 long-form videos per day on CPU (see TECH_SELECTION). Three channels at 1 video/day each fits. Four is tight.

## Other niches to test in Phase 3 (from the brief's "10 niches")

Personal productivity systems, cybersecurity awareness (could merge with CH01), geography and maps, psychology explained, true engineering failures (CH03 sub-format), economic history (CH02/CH04 crossover). They enter the niche database with the same scoring once real API data exists.

## New lines under consideration (2026-12-15, not scored yet)

These are formats more than niches, and they are scored in Phase 10 once trend data exists. Details and order are in [ROADMAP.md](ROADMAP.md).

- **Clip channels** (own long-form, permitted podcasts, open-license talks, permitted live streams): cheap per video and fast to test, but rights and reused-content policy are the main risk. Demand signal: views of the source, comment timestamps, chat spikes.
- **Kids learning** (alphabet, phonics, how to read, nursery rhymes, counting): huge and evergreen demand, curriculum-driven so easy to produce, but made-for-kids videos earn little ad revenue and carry the strictest policy. Revenue must come from volume and owned products.

## Decision needed

Approve which channels launch first. Recommended: **CH03 + CH04, with CH02 third** once QA disclaimers exist.
