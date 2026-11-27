-- 0009: video editing (Phase 5). Adds the 'metadata' status, brand palettes, render + media QA settings.
ALTER TABLE productions DROP CONSTRAINT IF EXISTS productions_status_check;
ALTER TABLE productions ADD CONSTRAINT productions_status_check CHECK (status IN (
  'queued','scripting','script_qa','storyboard','assets','tts','subtitles','rendering','video_qa','metadata',
  'awaiting_review','revision','approved','scheduled','published','rejected','failed'));

-- Brand palette per channel: background gradient (bg1 -> bg2), text, accent (highlighted words / karaoke fill).
UPDATE channels SET strategy = strategy || jsonb_build_object('brand', CASE id
  WHEN 'CH01' THEN '{"bg1": "#0f172a", "bg2": "#1e3a8a", "text": "#f8fafc", "accent": "#38bdf8"}'::jsonb
  WHEN 'CH02' THEN '{"bg1": "#052e16", "bg2": "#14532d", "text": "#f0fdf4", "accent": "#facc15"}'::jsonb
  WHEN 'CH03' THEN '{"bg1": "#020617", "bg2": "#3b0764", "text": "#faf5ff", "accent": "#f472b6"}'::jsonb
  ELSE             '{"bg1": "#1c1917", "bg2": "#7c2d12", "text": "#fff7ed", "accent": "#fbbf24"}'::jsonb END)
WHERE NOT strategy ? 'brand';

INSERT INTO settings (key, value) VALUES ('render', '{
  "width": 1080, "height": 1920, "fps": 30, "crf": 21, "preset": "veryfast",
  "loudness_lufs": -14, "true_peak_db": -1.5,
  "subtitle_margin_v": 420,
  "qa": {"lufs_min": -16.5, "lufs_max": -11.5, "true_peak_max": -1.0, "max_black_s": 0.5, "max_freeze_s": 4.0,
         "duration_tolerance_s": 1.0, "max_mb": 60}
}') ON CONFLICT (key) DO NOTHING;
