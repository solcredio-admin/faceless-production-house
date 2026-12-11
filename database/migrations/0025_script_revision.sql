-- 0025: structured script step and a Claude provider. Both are off until switched on:
--   UPDATE settings SET value = value || '{"script_revision": true}' WHERE key='content';   -- new structure
--   UPDATE settings SET value = value || '{"script_llm": "claude"}'  WHERE key='content';   -- Claude writes it
UPDATE settings SET value = value || '{"claude": {"provider": "anthropic", "model": "claude-opus-5-5",
  "api_key_env": "ANTHROPIC_API_KEY", "effort": "medium", "usd_per_1k_input": 0.004, "usd_per_1k_output": 0.02,
  "timeout_s": 600}}'::jsonb WHERE key='llm' AND NOT value ? 'claude';
UPDATE settings SET value = '{"script_revision": false, "script_llm": "writer"}'::jsonb || value WHERE key='content';
