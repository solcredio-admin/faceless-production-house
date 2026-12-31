-- 0042: scripts and titles come only from the Agy and Claude subscriptions (CLI_BRIDGE_URL); the local model is retired.
CREATE INDEX IF NOT EXISTS ai_usage_at ON ai_usage (at);

-- Every role that pointed at the local llama.cpp now names the bridge. Its other keys (temperature, timeout_s) stay.
UPDATE settings SET updated_at = now(), value = (
  SELECT jsonb_object_agg(role, CASE WHEN cfg->>'base_url' LIKE 'http://llm:%'
    THEN (cfg - 'base_url' - 'api_key_env') || '{"provider": "cli_bridge", "model": "cli-bridge"}' ELSE cfg END)
  FROM jsonb_each(value) AS r(role, cfg))
WHERE key = 'llm' AND value::text LIKE '%"http://llm:%';
