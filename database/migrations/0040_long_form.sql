-- 0040: Phase 12. Automated 16:9 episodes, Shorts cut from our own episodes, and thumbnail tests.
-- New episodes are off until switched on (benchmark the Mac first: an episode is 5 to 10 times a Short):
--   UPDATE settings SET value = jsonb_set(value, '{long,enabled}', 'true') WHERE key='content';
UPDATE settings SET value = jsonb_set(value, '{long}', '{
  "enabled": false, "channels": ["CH03", "CH04"], "per_week": 1, "min_topic_audience_score": 70,
  "min_words": 900, "max_words": 1400, "target_words": 1100,
  "clips": true, "package_test": true, "package_days": 4, "package_min_impressions": 200
}') WHERE key='content' AND NOT value ? 'long';

ALTER TABLE productions ADD COLUMN IF NOT EXISTS parent_id text REFERENCES productions(id);  -- the episode a Short was cut from
ALTER TABLE productions ADD COLUMN IF NOT EXISTS clip jsonb;                                  -- {"first", "last"}: scene numbers in the episode; "wave"
CREATE INDEX IF NOT EXISTS productions_parent ON productions (parent_id) WHERE parent_id IS NOT NULL;

-- A proven Short's topic may get one episode too, and an episode's Shorts share its topic.
DROP INDEX IF EXISTS productions_one_per_topic;
CREATE UNIQUE INDEX productions_one_per_topic ON productions (topic_id, format)
  WHERE parent_id IS NULL AND status NOT IN ('rejected', 'failed');

-- One row per title + thumbnail option of a published episode. Each thumbnail is live in turn; the best click-through rate stays.
CREATE TABLE IF NOT EXISTS package_tests (
  publication_id bigint NOT NULL REFERENCES publications(id),
  variant        int NOT NULL,
  archetype      text NOT NULL,
  thumb_text     text NOT NULL,
  image          bytea NOT NULL,   -- the JPEG itself: local files of a published video are cleaned up before the test ends
  live_from      timestamptz,
  live_to        timestamptz,
  impressions    int,
  ctr            numeric(8,5),
  outcome        text CHECK (outcome IN ('won','lost','inconclusive')),
  PRIMARY KEY (publication_id, variant)
);
