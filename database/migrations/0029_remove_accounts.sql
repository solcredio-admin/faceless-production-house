-- Removing an account hides and disconnects it; its published videos keep their history (publications references it).
ALTER TABLE platform_accounts ADD COLUMN IF NOT EXISTS removed_at timestamptz;

-- The owner asked for the unused test (dry run) account to go.
UPDATE platform_accounts SET removed_at=now() WHERE platform='dryrun' AND NOT enabled AND removed_at IS NULL;

CREATE OR REPLACE VIEW niche_accounts AS
  SELECT channel_id AS niche_id, platform, coalesce(label, settings->>'channel_title') AS handle, credential_ref,
         CASE WHEN enabled THEN 'active' WHEN platform='dryrun' OR connected_at IS NOT NULL THEN 'connected' ELSE 'pending' END AS status
  FROM platform_accounts WHERE removed_at IS NULL;
