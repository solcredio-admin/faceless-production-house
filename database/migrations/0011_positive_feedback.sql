-- 0011: "what's good" tags for approvals. They teach the writer what to keep doing (learning.lessons).
UPDATE settings SET value = jsonb_set(value, '{tags}', (value->'tags') || '{
  "great_hook":        {"positive": true, "stage": null, "guidance": "Approved videos opened with a concrete, surprising first line. Keep doing that."},
  "clear_explanation": {"positive": true, "stage": null, "guidance": "Approved videos explained one idea clearly with an everyday analogy. Keep that clarity."},
  "strong_story":      {"positive": true, "stage": null, "guidance": "Approved videos told a story with a turning point. Keep the narrative arc."},
  "good_pacing":       {"positive": true, "stage": null, "guidance": "Approved videos had short, varied sentences that breathe. Keep that rhythm."},
  "good_ending":       {"positive": true, "stage": null, "guidance": "Approved videos closed on a memorable line tied to the hook. Keep that."},
  "interesting_topic": {"positive": true, "stage": null, "guidance": null},
  "good_voice":        {"positive": true, "stage": null, "guidance": null},
  "good_visuals":      {"positive": true, "stage": null, "guidance": null}
}'::jsonb) WHERE key='feedback';
