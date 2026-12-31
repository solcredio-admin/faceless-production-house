-- 0041: every channel has its own presenter and world (worker/mac/motion/casts.py). CH05 leaves the style it shared for soft-clay.
UPDATE channels SET strategy = strategy || '{"style": "soft-clay"}'::jsonb WHERE id = 'CH05' AND strategy->>'style' IS DISTINCT FROM 'soft-clay';

-- Styles no longer compete per production: a channel keeps the style the viewers know it by.
UPDATE settings SET value = value || '{"style_arms": false}'::jsonb WHERE key = 'content' AND value->>'style_arms' IS DISTINCT FROM 'false';
