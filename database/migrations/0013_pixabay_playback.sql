-- 0013: Pixabay API compliance (https://pixabay.com/api/docs/) and a playback check before review.
-- Docs: "requests must be cached for 24 hours"; up to 100 requests per 60 s; show users where videos are from.
CREATE TABLE IF NOT EXISTS pixabay_cache (
  query_key  text PRIMARY KEY,         -- normalized query + params
  response   jsonb NOT NULL,
  fetched_at timestamptz NOT NULL DEFAULT now()
);

-- Pixabay video categories per channel (improves relevance).
UPDATE channels SET strategy = strategy || jsonb_build_object('pixabay_category', CASE id
  WHEN 'CH01' THEN 'computer' WHEN 'CH02' THEN 'business' WHEN 'CH03' THEN 'science' ELSE 'places' END);

-- 'staging': rendered, QA-passed, metadata done, being copied to TrueNAS and test-played. Only then 'awaiting_review'.
ALTER TABLE productions DROP CONSTRAINT IF EXISTS productions_status_check;
ALTER TABLE productions ADD CONSTRAINT productions_status_check CHECK (status IN (
  'queued','scripting','script_qa','storyboard','assets','tts','subtitles','rendering','video_qa','metadata','staging',
  'awaiting_review','revision','approved','scheduled','published','rejected','failed'));
