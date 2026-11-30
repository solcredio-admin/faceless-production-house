-- Let approval volume fill up to five distinct daily slots; preserve custom times and timezones.
UPDATE channels
SET daily_quota = 5,
    strategy = CASE
      WHEN strategy->'publish_times' IS NULL OR strategy->'publish_times' = '["18:00"]'::jsonb
        THEN strategy || '{"publish_times": ["09:00", "12:00", "15:00", "18:00", "21:00"]}'::jsonb
      ELSE strategy
    END;

ALTER TABLE channels DROP CONSTRAINT IF EXISTS channels_daily_quota_check;
ALTER TABLE channels ADD CONSTRAINT channels_daily_quota_check CHECK (daily_quota BETWEEN 1 AND 5);
