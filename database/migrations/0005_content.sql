-- 0005: content generation (Phase 4).

-- AI provider: any OpenAI-compatible endpoint. Local llama.cpp by default; a paid provider is a settings change
-- (base_url, model, api_key_env, prices), never a code change. Cost per call lands in ai_usage.
INSERT INTO settings (key, value) VALUES ('llm', '{
  "writer":     {"base_url": "http://llm:8080/v1", "model": "qwen3-4b-instruct-2507-q4_k_m", "api_key_env": null,
                 "usd_per_1k_input": 0, "usd_per_1k_output": 0, "temperature": 0.8, "timeout_s": 600}
}') ON CONFLICT (key) DO NOTHING;

INSERT INTO settings (key, value) VALUES ('content', '{
  "short":  {"min_words": 110, "max_words": 190, "target_words": 150},
  "max_in_flight_per_channel": 2,
  "min_topic_score": 70,
  "script_attempts": 3,
  "max_script_similarity": 0.45,
  "banned_phrases": ["in this video", "smash that like", "don''t forget to subscribe", "as an ai", "let''s dive in", "buckle up"],
  "hooks": ["question", "surprising_fact", "myth_vs_reality", "imagine", "countdown"],
  "templates": ["explainer", "story", "how_it_works", "what_if"]
}') ON CONFLICT (key) DO NOTHING;

-- One Kokoro voice per channel (brief: consistent voice profiles, different per channel).
UPDATE channels SET voice_profile = jsonb_build_object('engine', 'kokoro', 'speed', 1.0, 'voice',
  CASE id WHEN 'CH01' THEN 'am_adam' WHEN 'CH02' THEN 'bm_george' WHEN 'CH03' THEN 'am_michael' ELSE 'bm_lewis' END)
WHERE voice_profile = '{}'::jsonb;

CREATE SEQUENCE IF NOT EXISTS production_seq;
CREATE UNIQUE INDEX IF NOT EXISTS productions_one_per_topic ON productions (topic_id) WHERE status NOT IN ('rejected', 'failed');
ALTER TABLE claims ADD COLUMN IF NOT EXISTS production_id text REFERENCES productions(id);
