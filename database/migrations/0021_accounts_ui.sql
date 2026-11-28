-- 0021: publishing accounts are managed from the dashboard (Accounts page). Several accounts per platform per channel are allowed.
ALTER TABLE platform_accounts DROP CONSTRAINT IF EXISTS platform_accounts_channel_id_platform_key;
ALTER TABLE platform_accounts ADD COLUMN IF NOT EXISTS label text;
ALTER TABLE platform_accounts ADD COLUMN IF NOT EXISTS connected_at timestamptz;
ALTER TABLE platform_accounts ADD COLUMN IF NOT EXISTS created_at timestamptz NOT NULL DEFAULT now();

-- One-time OAuth "state" values tie a sign-in redirect back to the account that started it (10 minute lifetime).
CREATE TABLE IF NOT EXISTS oauth_states (
  state       text PRIMARY KEY,
  account_id  bigint NOT NULL REFERENCES platform_accounts(id) ON DELETE CASCADE,
  created_at  timestamptz NOT NULL DEFAULT now()
);
