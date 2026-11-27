-- 0014: animation worker. New status 'animating' (assets -> animating -> rendering) and a per-channel motion style.
ALTER TABLE productions DROP CONSTRAINT IF EXISTS productions_status_check;
ALTER TABLE productions ADD CONSTRAINT productions_status_check CHECK (status IN (
  'queued','scripting','script_qa','storyboard','assets','tts','subtitles','animating','rendering','video_qa','metadata','staging',
  'awaiting_review','revision','approved','scheduled','published','rejected','failed'));
UPDATE channels SET strategy = strategy || jsonb_build_object('animation_style', CASE id WHEN 'CH02' THEN 'slide' WHEN 'CH04' THEN 'slide' ELSE 'pop' END);
