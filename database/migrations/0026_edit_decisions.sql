-- 0026: LLM edit decisions (prompts/storyboard.md). Off until switched on; needs ANTHROPIC_API_KEY for 'claude':
--   UPDATE settings SET value = value || '{"edit_decisions": true}' WHERE key='content';
UPDATE settings SET value = '{"edit_decisions": false, "edit_llm": "claude"}'::jsonb || value WHERE key='content';
