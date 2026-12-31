-- 0043: emeruth-only Blender rendering. Drop retired Mac worker rows so the watchdog does not alert on them,
-- and raise stall_hours to fit 1-3 hour CPU Blender renders.
DELETE FROM workers WHERE host NOT IN ('emeruth', 'emeruth-blender');

UPDATE settings SET value = value || '{"stall_hours": 6}'::jsonb, updated_at = now()
WHERE key = 'ops' AND (value->>'stall_hours')::int <= 3;
