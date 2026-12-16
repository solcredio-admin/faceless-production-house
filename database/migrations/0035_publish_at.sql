-- 0035: optional per-video publish time chosen by the reviewer. NULL keeps the channel's shared slots (no behaviour change).
ALTER TABLE productions ADD COLUMN IF NOT EXISTS publish_at timestamptz;
