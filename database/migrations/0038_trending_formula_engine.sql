-- 0038: Phase 9 — Trending Formula Engine (Topic x Packaging x Outlier Intelligence).
-- Adds versioned `formulas` registry, multi-signal `trends` pool, `outlier_videos` table,
-- `formula_id` bandit arm on productions/feedback/topics, and `settings.trends` config.

CREATE TABLE IF NOT EXISTS formulas (
  id              text PRIMARY KEY,
  version         int NOT NULL DEFAULT 1,
  name            text NOT NULL,
  status          text NOT NULL DEFAULT 'active' CHECK (status IN ('draft','active','paused','retired')),
  origin          text NOT NULL DEFAULT 'curated' CHECK (origin IN ('curated','outlier','manual')),
  topic_archetype text NOT NULL,
  hook_pattern    text NOT NULL,
  narrative_arc   text NOT NULL,
  pacing_target   jsonb NOT NULL DEFAULT '{}'::jsonb,
  visual_style    text,
  title_pattern   text NOT NULL,
  audio_mood      text NOT NULL DEFAULT 'curious',
  spec            jsonb NOT NULL DEFAULT '{}'::jsonb,
  created_at      timestamptz NOT NULL DEFAULT now(),
  updated_at      timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS trends (
  id                    bigserial PRIMARY KEY,
  normalized            text NOT NULL UNIQUE,
  title                 text NOT NULL,
  summary               text,
  signals               jsonb NOT NULL DEFAULT '[]'::jsonb,
  source_count          int NOT NULL DEFAULT 1,
  trusted_source_count  int NOT NULL DEFAULT 0,
  trend_score           numeric(5,2) NOT NULL DEFAULT 0,
  velocity_score        numeric(5,2) NOT NULL DEFAULT 50,
  edu_score             numeric(5,2) NOT NULL DEFAULT 50,
  matched_channels      text[] NOT NULL DEFAULT '{}',
  matched_formula_id    text REFERENCES formulas(id) ON DELETE SET NULL,
  why_scored            text,
  wiki_article          text,
  status                text NOT NULL DEFAULT 'active' CHECK (status IN ('active','promoted','expired','dismissed')),
  first_seen_at         timestamptz NOT NULL DEFAULT now(),
  last_seen_at          timestamptz NOT NULL DEFAULT now(),
  expires_at            timestamptz NOT NULL DEFAULT now() + interval '7 days'
);

CREATE INDEX IF NOT EXISTS idx_trends_status_score ON trends (status, trend_score DESC);
CREATE INDEX IF NOT EXISTS idx_trends_last_seen ON trends (last_seen_at DESC);

CREATE TABLE IF NOT EXISTS outlier_videos (
  id                    bigserial PRIMARY KEY,
  platform              text NOT NULL DEFAULT 'youtube',
  video_id              text NOT NULL UNIQUE,
  channel_handle        text NOT NULL,
  channel_title         text,
  title                 text NOT NULL,
  url                   text NOT NULL,
  published_at          timestamptz,
  views                 bigint NOT NULL DEFAULT 0,
  channel_median_views  bigint NOT NULL DEFAULT 0,
  outlier_ratio         numeric(6,2) NOT NULL DEFAULT 1.0,
  duration_s            int,
  extracted_pattern     jsonb NOT NULL DEFAULT '{}'::jsonb,
  formula_id            text REFERENCES formulas(id) ON DELETE SET NULL,
  style_ref_id          text,
  analyzed_at           timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_outlier_videos_ratio ON outlier_videos (outlier_ratio DESC, analyzed_at DESC);

-- Wire formula_id into productions, feedback, and topics; link topics back to trends.
ALTER TABLE productions ADD COLUMN IF NOT EXISTS formula_id text REFERENCES formulas(id) ON DELETE SET NULL;
ALTER TABLE feedback ADD COLUMN IF NOT EXISTS formula_id text;
ALTER TABLE topics ADD COLUMN IF NOT EXISTS trend_id bigint REFERENCES trends(id) ON DELETE SET NULL;
ALTER TABLE topics ADD COLUMN IF NOT EXISTS formula_id text REFERENCES formulas(id) ON DELETE SET NULL;

CREATE INDEX IF NOT EXISTS idx_productions_formula ON productions (channel_id, formula_id) WHERE formula_id IS NOT NULL;
CREATE INDEX IF NOT EXISTS idx_feedback_formula ON feedback (channel_id, formula_id) WHERE formula_id IS NOT NULL;

-- Enable formula_arms in settings.content.
UPDATE settings
SET value = value || '{"formula_arms": true}'::jsonb
WHERE key = 'content' AND NOT value ? 'formula_arms';

-- Seed 6 distinct edutainment formulas so they immediately compete in the bandit.
INSERT INTO formulas (id, version, name, status, origin, topic_archetype, hook_pattern, narrative_arc, pacing_target, visual_style, title_pattern, audio_mood, spec)
VALUES
  (
    'curiosity-gap-explainer', 1, 'Curiosity Gap Explainer', 'active', 'curated',
    'breaking_discovery', 'question', 'explainer',
    '{"shot_length_s": 2.4, "beats": 5, "rehook_pct": 45, "target_words": 150}'::jsonb,
    'vox-explainer', 'mystery_object', 'curious',
    '{
      "hook_archetype": "curiosity_gap",
      "hook_guidance": "Open with a sharp, specific knowledge gap that makes the viewer need the answer immediately.",
      "arc_guidance": "Setup the anomaly, widen the tension at the midpoint, then reveal the core mechanism with one clear takeaway.",
      "title_guidance": "Name the mysterious object or phenomenon without giving away the answer (under 55 chars).",
      "visual_format": "diagram_breakdown"
    }'::jsonb
  ),
  (
    'myth-bust-contrast', 1, 'Myth-Bust Contrast', 'active', 'curated',
    'common_myth', 'myth_vs_reality', 'explainer',
    '{"shot_length_s": 2.2, "beats": 5, "rehook_pct": 40, "target_words": 145}'::jsonb,
    'flat-2d', 'contrast_framing', 'upbeat',
    '{
      "hook_archetype": "myth_bust",
      "hook_guidance": "State the widespread belief in 6 to 10 words, then immediately flip it with a concrete fact.",
      "arc_guidance": "Name the myth, show why people believe it, deliver the surprising counter-evidence, and end on what actually happens.",
      "title_guidance": "Use crisp contrast framing (e.g. X vs Y, or why a common belief is backwards).",
      "visual_format": "comparison_split"
    }'::jsonb
  ),
  (
    'scale-shock-comparison', 1, 'Scale Shock Comparison', 'active', 'curated',
    'scale_extreme', 'surprising_fact', 'how_it_works',
    '{"shot_length_s": 2.3, "beats": 5, "rehook_pct": 50, "target_words": 150}'::jsonb,
    'blender-3d', 'numeric_anchor', 'tense',
    '{
      "hook_archetype": "scale_shock",
      "hook_guidance": "Lead with one jaw-dropping verified number compared against an everyday human scale.",
      "arc_guidance": "Anchor the extreme number, escalate the comparison step by step, explain the physics or cause behind it, and land the consequence.",
      "title_guidance": "Lead with a concrete numeric anchor or extreme scale comparison.",
      "visual_format": "scale_comparison"
    }'::jsonb
  ),
  (
    'countdown-mechanism', 1, '3-Step Mechanism Countdown', 'active', 'curated',
    'hidden_mechanism', 'countdown', 'how_it_works',
    '{"shot_length_s": 2.1, "beats": 5, "rehook_pct": 45, "target_words": 155}'::jsonb,
    'stick-figure', 'numeric_anchor', 'upbeat',
    '{
      "hook_archetype": "countdown",
      "hook_guidance": "Promise 3 concrete steps or reasons in under 10 words, then jump straight into step 1.",
      "arc_guidance": "Deliver three tight, escalating beats where the third beat reframes the first two.",
      "title_guidance": "Use a compact number + clear promise (e.g. 3 reasons / 3 stages).",
      "visual_format": "stick_figure_explainer"
    }'::jsonb
  ),
  (
    'counterintuitive-consequence', 1, 'Counterintuitive Consequence', 'active', 'curated',
    'future_consequence', 'what_if', 'what_if',
    '{"shot_length_s": 2.5, "beats": 5, "rehook_pct": 45, "target_words": 150}'::jsonb,
    'vox-explainer', 'why_mechanism', 'tense',
    '{
      "hook_archetype": "counterintuitive_consequence",
      "hook_guidance": "Open with a surprising cause-and-effect reversal that sounds wrong until explained.",
      "arc_guidance": "State the counterintuitive result, walk through the hidden chain reaction, and close with the real-world implication.",
      "title_guidance": "Frame around a surprising why/how consequence.",
      "visual_format": "3d_cutaway"
    }'::jsonb
  ),
  (
    'timeline-turning-point', 1, 'Timeline Turning Point', 'active', 'curated',
    'historical_turning_point', 'imagine', 'story',
    '{"shot_length_s": 2.6, "beats": 5, "rehook_pct": 50, "target_words": 155}'::jsonb,
    'blender-3d', 'what_if_consequence', 'warm',
    '{
      "hook_archetype": "timeline_hook",
      "hook_guidance": "Drop the viewer directly into the exact year, place, and stakes in one vivid sentence.",
      "arc_guidance": "Establish the moment, build tension to the turning point, reveal the decision or accident, and connect it to today.",
      "title_guidance": "Anchor on the pivotal moment or turning point that changed what came after.",
      "visual_format": "timeline"
    }'::jsonb
  )
ON CONFLICT (id) DO NOTHING;

-- Trend Radar & Outlier Extractor configuration (strict low YouTube quota budget by default).
INSERT INTO settings (key, value) VALUES (
  'trends',
  '{
    "radar_interval_hours": 4,
    "outlier_interval_hours": 12,
    "youtube_daily_quota_budget": 400,
    "min_outlier_ratio": 3.0,
    "min_outlier_views": 50000,
    "promote_min_score": 68,
    "max_promote_per_run": 6,
    "google_trends_rss": [
      "https://trends.google.com/trending/rss?geo=US"
    ],
    "reddit_subreddits": [
      "todayilearned",
      "explainlikeimfive",
      "science",
      "space",
      "history",
      "psychology"
    ],
    "edu_rss": [
      {"name": "nasa", "url": "https://www.nasa.gov/news-release/feed/"},
      {"name": "smithsonian", "url": "https://www.smithsonianmag.com/rss/latest_articles/"},
      {"name": "sciencedaily", "url": "https://www.sciencedaily.com/rss/top/science.xml"},
      {"name": "arxiv_cs_ai", "url": "https://rss.arxiv.org/rss/cs.AI"},
      {"name": "arxiv_astro", "url": "https://rss.arxiv.org/rss/astro-ph"},
      {"name": "quantamagazine", "url": "https://api.quantamagazine.org/feed/"}
    ],
    "youtube_popular_categories": ["27", "28"],
    "benchmark_channels": [
      {"handle": "@veritasium", "name": "Veritasium", "uploads_playlist": "UUHnyfMqiRRG1u-2MsSQLbXA"},
      {"handle": "@kurzgesagt", "name": "Kurzgesagt", "uploads_playlist": "UUsXVk37bltHxD1rDPwtNM8Q"},
      {"handle": "@Vox", "name": "Vox", "uploads_playlist": "UUlFSU9_bUb4Rc6OYfTt5SPw"},
      {"handle": "@TEDEd", "name": "TED-Ed", "uploads_playlist": "UUsooa4yRKGN_zEE8iknghZA"},
      {"handle": "@SciShow", "name": "SciShow", "uploads_playlist": "UUZYTClx2T1of7BRZ86-8fow"},
      {"handle": "@RealLifeLore", "name": "RealLifeLore", "uploads_playlist": "UUP5tjEmvPItGyLhmjdwP7Ww"}
    ]
  }'::jsonb
) ON CONFLICT (key) DO NOTHING;
