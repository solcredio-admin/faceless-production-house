-- 0039: Phase 11 — Multimodal Autonomous QA, Surgical Auto-Revision & Graduated Autonomy.
-- Adds per-channel autonomy tiers (1=Supervised, 2=Spot-Check, 3=Autonomous),
-- automatic safety circuit-breakers, and multimodal_qa diagnostics on bot_reviews.

ALTER TABLE channels
  ADD COLUMN IF NOT EXISTS autonomy_tier int NOT NULL DEFAULT 2 CHECK (autonomy_tier IN (1, 2, 3));

ALTER TABLE channels
  ADD COLUMN IF NOT EXISTS circuit_breaker jsonb NOT NULL DEFAULT '{"tripped": false}'::jsonb;

ALTER TABLE bot_reviews
  ADD COLUMN IF NOT EXISTS multimodal_qa jsonb NOT NULL DEFAULT '{}'::jsonb;

-- Default autonomy & circuit-breaker policy settings.
INSERT INTO settings (key, value) VALUES (
  'autonomy',
  '{
    "spot_check_sample_pct": 10,
    "max_auto_revisions": 2,
    "retention_drop_pct": 20,
    "max_rejection_rate_pct": 65,
    "min_rejection_sample": 5,
    "vision_enabled": true
  }'::jsonb
) ON CONFLICT (key) DO NOTHING;
