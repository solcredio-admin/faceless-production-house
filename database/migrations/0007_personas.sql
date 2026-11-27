-- 0007: per-channel personas and voice speeds as bandit arms, so each channel's bots vary and learn in their own direction.
ALTER TABLE productions ADD COLUMN IF NOT EXISTS persona text;
ALTER TABLE productions ADD COLUMN IF NOT EXISTS voice_speed numeric(3,2);
ALTER TABLE feedback    ADD COLUMN IF NOT EXISTS persona text;
ALTER TABLE feedback    ADD COLUMN IF NOT EXISTS voice_speed numeric(3,2);

UPDATE channels SET strategy = strategy || jsonb_build_object(
  'voice_speeds', '[0.95, 1.0, 1.08]'::jsonb,
  'personas', CASE id
    WHEN 'CH01' THEN '[
      {"id": "pragmatic_engineer", "temperature": 0.7,  "style": "a practical engineer: clear, concrete, a little skeptical of hype, always grounds ideas in real tools and examples"},
      {"id": "curious_futurist",   "temperature": 0.9,  "style": "an enthusiastic but grounded futurist who connects technology to everyday life"}]'::jsonb
    WHEN 'CH02' THEN '[
      {"id": "case_study_analyst",   "temperature": 0.6,  "style": "a calm, precise analyst who explains the business mechanics behind events, never hype or advice"},
      {"id": "storyteller_reporter", "temperature": 0.85, "style": "a narrative reporter who follows the people and the decisions they made"}]'::jsonb
    WHEN 'CH03' THEN '[
      {"id": "wonder_explainer",   "temperature": 0.8,  "style": "an awe-driven explainer who makes scale, distance and physics feel tangible"},
      {"id": "engineer_breakdown", "temperature": 0.65, "style": "a methodical engineer who walks through how and why, step by step"}]'::jsonb
    ELSE '[
      {"id": "documentary_narrator", "temperature": 0.75, "style": "a measured documentary narrator with vivid scene-setting and period detail"},
      {"id": "mystery_detective",    "temperature": 0.9,  "style": "a detective who poses the puzzle first, then reveals the evidence piece by piece"}]'::jsonb
  END);
