-- Each channel keeps its own Blender look (owner, 2027-01-01), even if style testing is switched back on.
UPDATE channels SET strategy = strategy || '{"lock_style": true}'::jsonb WHERE NOT coalesce((strategy->>'lock_style')::boolean, false);
