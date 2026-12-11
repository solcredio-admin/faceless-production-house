-- 0028: niches and the curated upload workflow.
-- A niche IS a channel: the pipeline, reviews and publisher already key on channel_id, so the niche columns live on
-- channels and `niches` / `niche_accounts` are views. CH01-CH04 keep every current setting.
ALTER TABLE channels ADD COLUMN IF NOT EXISTS slug text;
ALTER TABLE channels ADD COLUMN IF NOT EXISTS description text NOT NULL DEFAULT '';
ALTER TABLE channels ADD COLUMN IF NOT EXISTS language text NOT NULL DEFAULT 'en';
UPDATE channels SET slug = niche WHERE slug IS NULL;
CREATE UNIQUE INDEX IF NOT EXISTS channels_slug ON channels (slug);

CREATE OR REPLACE VIEW niches AS
  SELECT id, name, coalesce(slug, lower(id)) AS slug, description,
         CASE WHEN status IN ('paused','retired') THEN 'paused' ELSE 'active' END AS status,
         coalesce(strategy->>'style', 'vox-explainer') AS default_style, language, created_at
  FROM channels;

-- platform_accounts.channel_id is NOT NULL, so one account belongs to exactly one niche.
CREATE OR REPLACE VIEW niche_accounts AS
  SELECT channel_id AS niche_id, platform, coalesce(label, settings->>'channel_title') AS handle, credential_ref,
         CASE WHEN enabled THEN 'active' WHEN platform='dryrun' OR connected_at IS NOT NULL THEN 'connected' ELSE 'pending' END AS status
  FROM platform_accounts;

ALTER TABLE productions ADD COLUMN IF NOT EXISTS source text NOT NULL DEFAULT 'auto' CHECK (source IN ('auto','video','script'));
ALTER TABLE productions DROP CONSTRAINT IF EXISTS productions_status_check;
ALTER TABLE productions ADD CONSTRAINT productions_status_check CHECK (status IN (
  'queued','scripting','script_qa','storyboard','assets','tts','subtitles','animating','rendering','video_qa','metadata','staging',
  'awaiting_review','revision','approved','scheduled','published','rejected','failed','ingest','transcribe','detect'));

CREATE TABLE IF NOT EXISTS uploads (
  id            text PRIMARY KEY,
  name          text NOT NULL,
  kind          text NOT NULL CHECK (kind IN ('video','script')),
  size          bigint NOT NULL,
  sha256        text NOT NULL,
  status        text NOT NULL CHECK (status IN ('receiving','inbox','assigned','refused','duplicate')),
  path          text,                                   -- relative to the NAS curated/ folder
  channel_id    text REFERENCES channels(id),
  production_id text REFERENCES productions(id),
  actor         text NOT NULL,
  note          text,
  created_at    timestamptz NOT NULL DEFAULT now()
);
CREATE UNIQUE INDEX IF NOT EXISTS uploads_one_per_file ON uploads (sha256) WHERE status IN ('inbox','assigned');
CREATE INDEX IF NOT EXISTS uploads_path ON uploads (path);

INSERT INTO settings (key, value) VALUES ('curated', '{"max_mb": 1024, "chunk_mb": 8, "max_seconds": 600}') ON CONFLICT (key) DO NOTHING;
