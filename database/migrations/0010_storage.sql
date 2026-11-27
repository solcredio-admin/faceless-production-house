-- 0010: NAS storage policy (owner, 2026-11-28). Unreviewed videos capped; approved uncapped until the NAS is
-- nearly full; rejected / published videos expire after N days while scripts, subtitles and metadata stay.
INSERT INTO settings (key, value) VALUES ('storage', '{
  "review_cap_gb": 100,
  "min_free_pct": 5,
  "rejected_video_days": 30,
  "published_video_days": 30
}') ON CONFLICT (key) DO NOTHING;

-- Stress test (owner, 2026-11-28): fill the review queue as fast as the hardware allows.
UPDATE settings SET value = value || '{"max_in_flight_per_channel": 40}' WHERE key='content';
UPDATE settings SET value = value || '{"research_min_interval_h": 1, "topic_pool_target": 60}' WHERE key='pipeline';
UPDATE settings SET value = value || '{"per_run_wikipedia_sample": 80}' WHERE key='topic_scoring';
