-- 0003: research engine. Trigram duplicate detection, editable scoring config, per-channel sources.
CREATE EXTENSION IF NOT EXISTS pg_trgm;
CREATE INDEX IF NOT EXISTS topics_normalized_trgm ON topics USING gin (normalized gin_trgm_ops);

CREATE TABLE IF NOT EXISTS settings (
  key        text PRIMARY KEY,
  value      jsonb NOT NULL,
  updated_at timestamptz NOT NULL DEFAULT now()
);

-- Weights and thresholds from the brief; edit this row (later: dashboard Settings) to retune without a deploy.
INSERT INTO settings (key, value) VALUES ('topic_scoring', '{
  "weights": {"demand": 20, "trend": 15, "competition": 15, "monetization": 15,
              "evergreen": 10, "originality": 10, "feasibility": 10, "reliability": 5},
  "thresholds": {"priority": 85, "approved": 70, "research": 55},
  "duplicate_similarity": 0.6,
  "per_run_wikipedia_sample": 40
}') ON CONFLICT (key) DO NOTHING;

-- Monetization from the Phase 1 desk research (0-100); refined by real revenue later.
UPDATE channels SET strategy = strategy || jsonb_build_object(
  'monetization', CASE id WHEN 'CH01' THEN 100 WHEN 'CH02' THEN 100 ELSE 50 END,
  'excluded', CASE id WHEN 'CH02' THEN '["stock tips","crypto price","get rich","investment advice"]'::jsonb
                      ELSE '["massacre","genocide","suicide","terrorist attack"]'::jsonb END,
  'wikipedia_categories', CASE id
    WHEN 'CH01' THEN '["Applications of artificial intelligence","Computer security exploits","Automation"]'::jsonb
    WHEN 'CH02' THEN '["Business models","Economic bubbles","Corporate scandals","Financial crises"]'::jsonb
    WHEN 'CH03' THEN '["Engineering failures","Megaprojects","Unsolved problems in physics","Space telescopes","Space probes"]'::jsonb
    WHEN 'CH04' THEN '["Ancient Greek technology","Ancient Roman technology","Undeciphered writing systems"]'::jsonb END,
  'rss', CASE id
    WHEN 'CH01' THEN '["https://www.technologyreview.com/feed/","https://krebsonsecurity.com/feed/","https://feeds.arstechnica.com/arstechnica/technology-lab"]'::jsonb
    WHEN 'CH02' THEN '["https://www.economist.com/finance-and-economics/rss.xml","https://feeds.npr.org/1006/rss.xml"]'::jsonb
    WHEN 'CH03' THEN '["https://www.sciencedaily.com/rss/top/science.xml","https://www.nasa.gov/news-release/feed/","https://phys.org/rss-feed/"]'::jsonb
    WHEN 'CH04' THEN '["https://www.smithsonianmag.com/rss/history/","https://www.historyextra.com/feed/"]'::jsonb END);
