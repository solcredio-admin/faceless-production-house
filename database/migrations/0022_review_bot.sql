-- 0022: feedback-guided review bot, enabled by default with a private-host admin toggle.
INSERT INTO settings (key, value) VALUES ('review_bot', '{"enabled": true}')
ON CONFLICT (key) DO NOTHING;

CREATE TABLE IF NOT EXISTS bot_reviews (
  id            bigserial PRIMARY KEY,
  production_id text NOT NULL REFERENCES productions(id),
  render_sha256 text NOT NULL,
  decision      text NOT NULL CHECK (decision IN ('approve','reject','abstain')),
  confidence    numeric(4,3) NOT NULL CHECK (confidence BETWEEN 0 AND 1),
  reasons       text[] NOT NULL DEFAULT '{}',
  notes         text NOT NULL,
  model         text NOT NULL,
  created_at    timestamptz NOT NULL DEFAULT now(),
  UNIQUE (production_id, render_sha256)
);
