-- 0004: pull-based pipeline. The worker's feeder keeps each stage's input pool topped up (see app.py STAGES).
INSERT INTO settings (key, value) VALUES ('pipeline', '{
  "feeder_interval_s": 300,
  "topic_pool_target": 30,
  "research_min_interval_h": 6
}') ON CONFLICT (key) DO NOTHING;

-- Deterministic topic QA rules (brief section 5). The LLM claim check joins in Phase 4.
INSERT INTO settings (key, value) VALUES ('topic_qa', '{
  "min_demand_score": 20,
  "min_article_bytes": 8000,
  "max_news_age_days": 30,
  "sensitive": ["suicide", "self-harm", "abuse", "rape", "terror", "massacre", "genocide", "shooting", "overdose", "extremis"],
  "not_advertiser_friendly": ["porn", "sex", "drug", "drugs", "gore", "nazi", "torture", "gambling", "casino"]
}') ON CONFLICT (key) DO NOTHING;

CREATE INDEX IF NOT EXISTS topics_needs_qa ON topics (id) WHERE qa IS NULL;
CREATE INDEX IF NOT EXISTS jobs_kind_status ON jobs (kind, status);
