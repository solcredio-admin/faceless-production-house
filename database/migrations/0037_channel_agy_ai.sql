-- 0037: 6th niche channel (CH06) — Ask Agy: AI & The Mind.
-- Unified talking-head duo ("Host" talking to "Agy") covering up-to-date AI news, leading AI tool features,
-- and the psychology underneath (how AI helps vs. the cognitive dependency, manipulation, or quiet dread it brings).
-- Uses two unified Kokoro voices (Host: am_michael, Agy: bf_emma) and locked dialogue-3d Agy character visuals,
-- while templates, hooks, personas, QA profiles, and topic selection self-improve via the learning loop.

INSERT INTO channels (id, name, niche, slug, description, language, status, daily_quota, voice_profile, strategy)
VALUES (
  'CH06',
  'Ask Agy: AI & The Mind',
  'agy-ai-mind',
  'agy-ai-mind',
  'Up-to-date AI news, leading AI tool features, and the hidden human psychology (help vs. dread) explained in a two-voice conversation with Agy.',
  'en',
  'active',
  5,
  '{
    "engine": "kokoro",
    "speed": 1.0,
    "voice": "am_michael",
    "partner_voice": "bf_emma",
    "host_name": "Host",
    "partner_name": "Agy"
  }'::jsonb,
  '{
    "style": "dialogue-3d",
    "lock_style": true,
    "dialogue": true,
    "partner_name": "Agy",
    "character_preset": "agy_antigravity",
    "setting": "cozy_room",
    "direct_news": true,
    "rss_max_age_days": 7,
    "monetization": 100,
    "timezone": "Asia/Manila",
    "publish_times": ["09:00", "12:00", "15:00", "18:00", "21:00"],
    "voice_speeds": [0.96, 1.0, 1.06],
    "brand": {"bg1": "#111427", "bg2": "#3186ff", "text": "#f8fafc", "accent": "#3186ff"},
    "angle": "what this leading AI tool or feature can actually help you do today, and the hidden psychological hook, dependency, or quiet dread it brings with it",
    "qa": {"min_words": 120, "max_words": 185, "max_hook_words": 12, "min_specificity": 5.0},
    "youtube_category_id": "28",
    "youtube_queries": [
      "new AI tool feature",
      "AI news breakthrough",
      "AI psychology human behavior"
    ],
    "rss": [
      "https://www.technologyreview.com/feed/",
      "https://feeds.arstechnica.com/arstechnica/technology-lab",
      "https://techcrunch.com/category/artificial-intelligence/feed/",
      "https://www.theverge.com/rss/ai-artificial-intelligence/index.xml",
      "https://venturebeat.com/category/ai/feed/",
      "https://www.wired.com/feed/tag/ai/latest/rss"
    ],
    "wikipedia_categories": [
      "Large language models",
      "Generative artificial intelligence",
      "AI alignment",
      "Human-computer interaction",
      "Cognitive biases",
      "Automation bias",
      "Algorithmic bias"
    ],
    "excluded": [
      "massacre",
      "genocide",
      "suicide",
      "terrorist attack",
      "crypto price",
      "stock tips"
    ],
    "category": "science",
    "stock_fallbacks": ["artificial intelligence", "neural network", "computer screen", "human brain"],
    "personas": [
      {
        "id": "calm_uncanny",
        "temperature": 0.72,
        "style": "a crisp two-person conversation where the Host is practical and curious, and Agy is articulate, insightful, and quietly unsettling when unpacking the psychology behind new AI tools"
      },
      {
        "id": "skeptical_mirror",
        "temperature": 0.85,
        "style": "a fast-paced two-person debate where the Host pushes back on AI hype and convenience, and Agy calmly demonstrates both the genuine superpower and the psychological cost humans overlook"
      }
    ]
  }'::jsonb
)
ON CONFLICT (id) DO NOTHING;
