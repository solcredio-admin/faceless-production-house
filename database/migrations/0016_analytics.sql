-- 0016: analytics and portfolio intelligence (Phase 7).
INSERT INTO settings (key, value) VALUES ('analytics', '{
  "buckets": {"24h": 1, "48h": 2, "7d": 7, "28d": 28},
  "score_weights": {"views": 40, "avg_view_pct": 30, "engagement": 15, "subs_per_1k": 15},
  "reward_bucket": "7d",
  "min_videos_for_learning": 5
}') ON CONFLICT (key) DO NOTHING;

INSERT INTO settings (key, value) VALUES ('portfolio', '{
  "min_sample": 10,
  "grow":  {"min_trend": 1.2, "min_avg_view_pct": 50},
  "pause": {"max_trend": 0.8, "max_views_vs_portfolio": 0.25, "max_avg_view_pct": 35},
  "auto_pause_on_budget": true
}') ON CONFLICT (key) DO NOTHING;

CREATE TABLE IF NOT EXISTS channel_reviews (           -- history of every classification and why
  id          bigserial PRIMARY KEY,
  channel_id  text NOT NULL REFERENCES channels(id),
  class       text NOT NULL CHECK (class IN ('GROW','OPTIMIZE','PAUSE','INSUFFICIENT_DATA')),
  stats       jsonb NOT NULL,
  reasons     text[] NOT NULL DEFAULT '{}',
  action      text,                                  -- e.g. 'auto_paused_budget'; retirement is never automatic
  created_at  timestamptz NOT NULL DEFAULT now()
);

ALTER TABLE metrics_snapshots ADD COLUMN IF NOT EXISTS score numeric(5,2);   -- percentile score within channel + bucket
