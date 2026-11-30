-- 0015: publishing (Phase 6). Platform-independent publications with per-platform adapters.
-- 'dryrun' is a test adapter: it exercises scheduling, hash checks, upload and verification without touching any platform.
ALTER TABLE platform_accounts DROP CONSTRAINT IF EXISTS platform_accounts_platform_check;
ALTER TABLE platform_accounts ADD CONSTRAINT platform_accounts_platform_check CHECK (platform IN ('youtube','tiktok','instagram','facebook','dryrun'));
ALTER TABLE platform_accounts ADD COLUMN IF NOT EXISTS settings jsonb NOT NULL DEFAULT '{}';   -- e.g. {"privacy": "public"}

ALTER TABLE publications ADD COLUMN IF NOT EXISTS published_at timestamptz;
ALTER TABLE publications ADD COLUMN IF NOT EXISTS detail jsonb NOT NULL DEFAULT '{}';
ALTER TABLE publications DROP CONSTRAINT IF EXISTS publications_status_check;
ALTER TABLE publications ADD CONSTRAINT publications_status_check CHECK (status IN
  ('scheduled','uploading','processing','published','failed','removed','blocked'));
CREATE INDEX IF NOT EXISTS publications_due ON publications (scheduled_for) WHERE status = 'scheduled';

-- Default schedule: up to five Shorts a day per channel at distinct Manila times (changeable per channel).
UPDATE channels SET strategy = strategy || '{"publish_times": ["09:00", "12:00", "15:00", "18:00", "21:00"], "timezone": "Asia/Manila"}'::jsonb
WHERE NOT strategy ? 'publish_times';

INSERT INTO settings (key, value) VALUES ('publishing', '{
  "min_lead_minutes": 30,
  "youtube": {"privacy": "private", "category_id": "27", "notify_subscribers": true},
  "auto_publish": false
}') ON CONFLICT (key) DO NOTHING;

-- One dry-run account per channel, disabled. Enable to test the whole publishing path end to end.
INSERT INTO platform_accounts (channel_id, platform, external_id, credential_ref, enabled)
SELECT id, 'dryrun', 'dryrun-' || id, 'none', false FROM channels ON CONFLICT (channel_id, platform) DO NOTHING;
