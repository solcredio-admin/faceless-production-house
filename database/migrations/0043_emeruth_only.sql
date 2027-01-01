-- Emeruth draws everything now. Forget the two retired Mac renderers ('epoch' marks a worker that was switched off),
-- and allow for Blender taking about 2 hours a video before "no new video reached review" is raised.
DELETE FROM workers WHERE kind = 'render+curated_storyboard' AND heartbeat_at = 'epoch';

UPDATE settings SET value = value || '{"stall_hours": 6}'::jsonb, updated_at = now()
WHERE key = 'ops' AND (value->>'stall_hours')::int <= 3;
