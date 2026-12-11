-- 0027: styles as bandit arms. Off by default; turn on once the Mac renderer draws the styles.
ALTER TABLE productions ADD COLUMN IF NOT EXISTS style text;
ALTER TABLE feedback ADD COLUMN IF NOT EXISTS style text;
UPDATE settings SET value = value || '{"style_arms": false}'::jsonb WHERE key = 'content' AND NOT value ? 'style_arms';
