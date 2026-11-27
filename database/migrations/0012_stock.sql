-- 0012: licensed stock footage (Pixabay). Fallback search terms per channel when a scene's own keywords find nothing.
UPDATE channels SET strategy = strategy || jsonb_build_object('stock_fallbacks', CASE id
  WHEN 'CH01' THEN '["technology", "computer code", "data center", "circuit board"]'::jsonb
  WHEN 'CH02' THEN '["business", "finance", "money", "city office"]'::jsonb
  WHEN 'CH03' THEN '["space", "science", "laboratory", "engineering"]'::jsonb
  ELSE             '["ancient ruins", "history", "old map", "museum"]'::jsonb END);
