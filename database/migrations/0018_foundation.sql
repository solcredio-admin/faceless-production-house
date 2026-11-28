-- 0018: Phase 2 refinement. Indexes for the feeder/dashboard hot paths and job retention support.
CREATE INDEX IF NOT EXISTS productions_status ON productions (status);
CREATE INDEX IF NOT EXISTS topics_channel_status ON topics (channel_id, status);
CREATE INDEX IF NOT EXISTS events_action_at ON events (action, at DESC);
CREATE INDEX IF NOT EXISTS jobs_finished ON jobs (status, finished_at) WHERE status IN ('done', 'failed');
UPDATE settings SET value = value || '{"job_retention_days": 30}' WHERE key='ops';
