-- CH05 picks its own topics again (owner, 2027-01-02): the small model checks each new topic fits the channel,
-- so approval is no longer needed. Unused, unapproved CH05 topics are judged again by the fit check.
UPDATE channels SET strategy = (strategy - 'require_topic_approval') || '{"fit_check": true}'::jsonb WHERE id = 'CH05';
UPDATE topics SET qa = NULL WHERE channel_id = 'CH05' AND status IN ('candidate', 'research')
  AND NOT coalesce((qa->'checks'->>'fits_channel') IS NOT NULL, false)
  AND id NOT IN (SELECT topic_id FROM productions);
