-- 0006: reviewer feedback and learning. Every review is kept; lessons and bandit choices are derived from it.
CREATE TABLE IF NOT EXISTS feedback (
  id             bigserial PRIMARY KEY,
  production_id  text NOT NULL REFERENCES productions(id),
  channel_id     text NOT NULL REFERENCES channels(id),
  decision       text NOT NULL CHECK (decision IN ('approve', 'revise', 'reject')),
  reasons        text[] NOT NULL DEFAULT '{}',   -- tags from settings.feedback.tags
  notes          text,                           -- the reviewer's own words; fed to the next scripts verbatim
  reviewer       text NOT NULL,
  stage          text,                           -- production status when reviewed
  template       text,
  hook_type      text,
  created_at     timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS feedback_channel ON feedback (channel_id, created_at DESC);

-- Reason tags -> what changes next time. "stage" = where a 'revise' sends the production back to.
INSERT INTO settings (key, value) VALUES ('feedback', '{
  "tags": {
    "weak_hook":       {"stage": "scripting", "guidance": "Make the first sentence a sharper hook: a concrete, surprising detail, under 15 words."},
    "too_generic":     {"stage": "scripting", "guidance": "Avoid generic statements; every sentence must carry a specific fact, name, date or example from the fact sheet."},
    "factual_error":   {"stage": "scripting", "guidance": "Stay strictly within the fact sheet; do not infer, generalise or add claims."},
    "boring_topic":    {"stage": null,        "guidance": null},
    "wrong_niche":     {"stage": null,        "guidance": null},
    "bad_structure":   {"stage": "scripting", "guidance": "Give the script a clear arc: hook, context, one main idea, payoff, closing line."},
    "too_long":        {"stage": "scripting", "guidance": "Write tighter: aim for the low end of the word range and cut filler."},
    "tone":            {"stage": "scripting", "guidance": "Use a warmer, conversational tone; no hype words, no lecturing."},
    "repetitive":      {"stage": "scripting", "guidance": "Do not reuse phrasing, openings or closing lines from earlier videos; vary sentence rhythm."},
    "weak_ending":     {"stage": "scripting", "guidance": "End on a memorable, specific closing line that ties back to the hook."},
    "voice":           {"stage": "tts",       "guidance": null},
    "pacing":          {"stage": "tts",       "guidance": "Use shorter sentences so the narration breathes."},
    "subtitles":       {"stage": "subtitles", "guidance": null},
    "visuals":         {"stage": "assets",    "guidance": null},
    "other":           {"stage": "scripting", "guidance": null}
  },
  "lessons_window": 20,
  "notes_in_prompt": 5,
  "topic_penalty": 15
}') ON CONFLICT (key) DO NOTHING;
