-- 0008: per-channel QA profiles ("taste"). They start different and calibrate themselves from feedback
-- (later: analytics). History of every change is in events (action 'qa_calibrated').
UPDATE channels SET strategy = strategy || jsonb_build_object('qa', CASE id
  WHEN 'CH01' THEN '{"min_words": 110, "max_words": 180, "max_hook_words": 18, "min_specificity": 6.0}'::jsonb
  WHEN 'CH02' THEN '{"min_words": 120, "max_words": 190, "max_hook_words": 20, "min_specificity": 7.0}'::jsonb
  WHEN 'CH03' THEN '{"min_words": 110, "max_words": 185, "max_hook_words": 16, "min_specificity": 5.0}'::jsonb
  ELSE             '{"min_words": 120, "max_words": 190, "max_hook_words": 22, "min_specificity": 6.0}'::jsonb END)
WHERE NOT strategy ? 'qa';
