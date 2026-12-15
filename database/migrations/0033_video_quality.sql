-- Retention in the first seconds counts towards a video's score; each channel gets its own point of view.
UPDATE settings SET value = jsonb_set(value, '{score_weights,hook_retention}', '30') WHERE key = 'analytics';

UPDATE channels c SET strategy = jsonb_set(c.strategy, '{angle}', to_jsonb(v.angle))
FROM (VALUES
  ('CH01', 'what this changes for someone who builds or uses the tool'),
  ('CH02', 'who paid, who earned, and the decision that caused it'),
  ('CH03', 'make scale and forces physical by comparing them with everyday things'),
  ('CH04', 'the moment it could have gone differently'),
  ('CH05', 'where people notice this in their own behaviour')
) AS v(id, angle)
WHERE c.id = v.id AND NOT c.strategy ? 'angle';
