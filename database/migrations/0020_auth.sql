-- 0020: user accounts, roles and sessions for the dashboard (owner: reviewer-only users; review tab public).
CREATE TABLE IF NOT EXISTS users (
  id            bigserial PRIMARY KEY,
  username      text NOT NULL UNIQUE CHECK (username ~ '^[a-z0-9._-]{3,32}$'),
  password_hash text NOT NULL,                  -- scrypt$N$r$p$salt_b64$hash_b64
  role          text NOT NULL CHECK (role IN ('admin', 'reviewer')),
  active        boolean NOT NULL DEFAULT true,
  must_change   boolean NOT NULL DEFAULT true,  -- temporary passwords must be changed on first login
  created_at    timestamptz NOT NULL DEFAULT now(),
  last_login    timestamptz
);

CREATE TABLE IF NOT EXISTS sessions (
  token_hash  text PRIMARY KEY,                 -- sha256 of the cookie token; the token itself is never stored
  user_id     bigint NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  created_at  timestamptz NOT NULL DEFAULT now(),
  expires_at  timestamptz NOT NULL,
  ip          text,
  user_agent  text
);
CREATE INDEX IF NOT EXISTS sessions_user ON sessions (user_id);

CREATE TABLE IF NOT EXISTS login_attempts (     -- rate limiting / lockout, also an audit trail of logins
  id        bigserial PRIMARY KEY,
  username  text,
  ip        text,
  success   boolean NOT NULL,
  at        timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS login_attempts_recent ON login_attempts (at DESC);

ALTER TABLE feedback ADD COLUMN IF NOT EXISTS user_id bigint REFERENCES users(id);
