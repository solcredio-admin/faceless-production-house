"""AI provider abstraction. One function, any OpenAI-compatible endpoint (llama.cpp locally, or a paid API).

The provider for a role ("writer", later "classifier") comes from settings.llm, so swapping models or
providers is a settings change. Every call is logged to ai_usage with tokens, seconds and cost.
"""
import json, os, time, urllib.request



def complete(conn, role, messages, max_tokens=600, production_id=None, task=None, temperature=None):
    cfg = conn.execute("SELECT value->%s FROM settings WHERE key='llm'", (role,)).fetchone()[0]
    if not cfg:
        raise RuntimeError(f"no LLM configured for role {role!r} in settings.llm")
    headers = {"Content-Type": "application/json"}
    if cfg.get("api_key_env"):
        headers["Authorization"] = "Bearer " + os.environ[cfg["api_key_env"]]
    body = {"model": cfg["model"], "messages": messages, "max_tokens": max_tokens,
            "temperature": cfg.get("temperature", 0.7) if temperature is None else temperature}
    t0 = time.time()
    req = urllib.request.Request(cfg["base_url"].rstrip("/") + "/chat/completions", json.dumps(body).encode(), headers)
    with urllib.request.urlopen(req, timeout=cfg.get("timeout_s", 600)) as r:
        d = json.loads(r.read())
    secs = time.time() - t0
    u = d.get("usage", {})
    tin, tout = u.get("prompt_tokens", 0), u.get("completion_tokens", 0)
    cost = tin / 1000 * cfg.get("usd_per_1k_input", 0) + tout / 1000 * cfg.get("usd_per_1k_output", 0)
    conn.execute("INSERT INTO ai_usage (production_id, provider, model, task, input_tokens, output_tokens, seconds, cost_usd) "
                 "VALUES (%s,%s,%s,%s,%s,%s,%s,%s)",
                 (production_id, cfg["base_url"], cfg["model"], task or role, tin, tout, round(secs, 2), round(cost, 4)))
    if production_id and cost:
        conn.execute("UPDATE productions SET cost_usd = cost_usd + %s WHERE id=%s", (cost, production_id))
    return d["choices"][0]["message"]["content"], {"input_tokens": tin, "output_tokens": tout, "seconds": round(secs, 1), "cost_usd": cost}
