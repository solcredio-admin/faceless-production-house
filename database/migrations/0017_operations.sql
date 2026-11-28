-- 0017: autonomous operation (Phase 8): watchdog alerts, daily/weekly reports, local housekeeping.
CREATE TABLE IF NOT EXISTS alerts (                   -- one row per problem; Telegram fires on open and on resolve, never repeatedly
  key        text PRIMARY KEY,
  state      text NOT NULL CHECK (state IN ('open','resolved')),
  message    text NOT NULL,
  opened_at  timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS reports (
  id         bigserial PRIMARY KEY,
  kind       text NOT NULL CHECK (kind IN ('daily','weekly')),
  period     text NOT NULL,                          -- e.g. 2026-11-28 or 2026-W48
  body       text NOT NULL,                          -- plain text, also sent to Telegram
  data       jsonb NOT NULL DEFAULT '{}',
  created_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (kind, period)
);

INSERT INTO settings (key, value) VALUES ('ops', '{
  "timezone": "Asia/Manila",
  "watchdog_minutes": 10,
  "local_min_free_gb": 10,
  "stall_hours": 3,
  "daily_report_hour": 20,
  "weekly_report_weekday": 0,
  "weekly_report_hour": 9,
  "local_keep_days_after_archive": 3
}') ON CONFLICT (key) DO NOTHING;
