-- CH05's sources bring in off-niche pages, so it only uses topics the owner approved (2027-01-02).
UPDATE channels SET strategy = strategy || '{"require_topic_approval": true}'::jsonb WHERE id = 'CH05';
