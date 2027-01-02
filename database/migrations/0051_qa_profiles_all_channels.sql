-- 0051: ensure every channel (including CH05) has a QA profile so review and 7-day analytics calibration never skip it.
UPDATE channels
SET strategy = strategy || jsonb_build_object(
  'qa', '{"min_words": 120, "max_words": 190, "max_hook_words": 12, "min_specificity": 6.0}'::jsonb
)
WHERE NOT strategy ? 'qa';
