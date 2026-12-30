"""AI provider abstraction. One function: any OpenAI-compatible endpoint (llama.cpp locally), Claude through
the Anthropic SDK, or the host-side `claude`/`agy` CLI bridge (`CLI_BRIDGE_URL`) with automatic failover
to local `llama.cpp` when subscription limits are reached so video production never stalls.

The provider for a role ("writer", later "classifier") comes from settings.llm, so swapping models or
providers is a settings change. Every call is logged to ai_usage with tokens, seconds and cost.
"""
import json, logging, os, time, urllib.error, urllib.request

log = logging.getLogger("llm")


def _cli_bridge(messages, schema, timeout_s=600):
    """Call host-side `scripts/cli_bridge.py` (round-robin claude <-> agy). Raises on limit/error."""
    url = (os.environ.get("CLI_BRIDGE_URL") or "").strip().rstrip("/")
    if not url:
        raise RuntimeError("CLI_BRIDGE_URL is not configured")
    headers = {"Content-Type": "application/json"}
    token = os.environ.get("CLI_BRIDGE_TOKEN") or os.environ.get("WORKER_TOKEN") or ""
    if token:
        headers["Authorization"] = f"Bearer {token}"
    body = {"messages": messages, "schema": schema, "timeout": int(timeout_s)}
    req = urllib.request.Request(f"{url}/complete", json.dumps(body).encode(), headers)
    with urllib.request.urlopen(req, timeout=int(timeout_s) + 15) as r:
        d = json.loads(r.read())
    u = d.get("usage") or {}
    return (
        d["text"],
        int(u.get("input_tokens") or 0),
        int(u.get("output_tokens") or 0),
        str(u.get("provider") or "cli-bridge"),
        str(u.get("model") or "cli-bridge"),
    )



def _openai(cfg, messages, max_tokens, temperature, schema):
    headers = {"Content-Type": "application/json"}
    if cfg.get("api_key_env"):
        headers["Authorization"] = "Bearer " + os.environ[cfg["api_key_env"]]
    body = {"model": cfg["model"], "messages": messages, "max_tokens": max_tokens,
            "temperature": cfg.get("temperature", 0.7) if temperature is None else temperature}
    if schema:
        body["response_format"] = {"type": "json_schema", "json_schema": {"name": "reply", "schema": schema}}
    req = urllib.request.Request(cfg["base_url"].rstrip("/") + "/chat/completions", json.dumps(body).encode(), headers)
    for wait in (10, 30, 60, None):  # 503: llama.cpp is loading or busy; 500: calls running together overflowed its shared context
        try:
            with urllib.request.urlopen(req, timeout=cfg.get("timeout_s", 600)) as r:
                d = json.loads(r.read())
            break
        except urllib.error.HTTPError as e:
            if e.code not in (500, 503) or wait is None:
                raise
            time.sleep(wait)
    u = d.get("usage", {})
    return d["choices"][0]["message"]["content"], u.get("prompt_tokens", 0), u.get("completion_tokens", 0), cfg["base_url"]


def _anthropic(cfg, messages, schema):
    """Claude. No temperature or small max_tokens: current models reject sampling settings and think before answering."""
    import anthropic  # only needed when a role is switched to Claude

    key = os.environ.get(cfg["api_key_env"])
    if not key:
        raise RuntimeError(f"{cfg['api_key_env']} is not set; add it to the .env file")
    output = {"effort": cfg.get("effort", "medium")}
    if schema:
        output["format"] = {"type": "json_schema", "schema": schema}
    client = anthropic.Anthropic(api_key=key, timeout=cfg.get("timeout_s", 600))
    r = client.beta.messages.create(
        model=cfg["model"], max_tokens=16000, output_config=output,
        betas=["server-side-fallback-2026-07-01"], fallbacks="default",  # a safety decline is retried server side
        system="\n\n".join(m["content"] for m in messages if m["role"] == "system"),
        messages=[m for m in messages if m["role"] != "system"])
    text = "".join(b.text for b in r.content if b.type == "text")
    if r.stop_reason in ("refusal", "max_tokens"):
        text = RuntimeError(f"Claude stopped with {r.stop_reason}")  # raised after the tokens are logged
    return text, r.usage.input_tokens, r.usage.output_tokens, "anthropic"


CLI_TASKS = {"script_revision", "storyboard_edit", "style_draft", "motion_2d", "long_script", "packaging", "visual_queries"}


def cli_subs_enabled(conn):
    """Global kill switch in settings.cli_subs (default True). False stops all Claude/Agy CLI usage."""
    if os.environ.get("CLI_KILL_SWITCH", "").strip().lower() in ("1", "true", "yes", "on"):
        return False
    try:
        row = conn.execute("SELECT value->>'enabled' FROM settings WHERE key='cli_subs'").fetchone()
        return row is None or row[0] != "false"
    except Exception:
        return True


def complete(conn, role, messages, max_tokens=600, production_id=None, task=None, temperature=None, schema=None, prefer_cli=None):
    cfg = conn.execute("SELECT value->%s FROM settings WHERE key='llm'", (role,)).fetchone()[0]
    if not cfg:
        raise RuntimeError(f"no LLM configured for role {role!r} in settings.llm")
    t0 = time.time()
    model_used = cfg["model"]
    want_cli = (prefer_cli if prefer_cli is not None else (task in CLI_TASKS or cfg.get("provider") == "cli_bridge"))
    use_cli = bool(want_cli and (os.environ.get("CLI_BRIDGE_URL") or "").strip() and cli_subs_enabled(conn))
    if use_cli:
        try:
            text, tin, tout, provider, model_used = _cli_bridge(messages, schema, timeout_s=cfg.get("timeout_s", 600))
        except Exception as e:
            log.warning("CLI bridge failed/limited (%s); falling back to %s", str(e)[:180], cfg.get("provider", "openai"))
            use_cli = False
    if not use_cli:
        if cfg.get("provider") == "anthropic":
            if os.environ.get(cfg.get("api_key_env", "")):
                text, tin, tout, provider = _anthropic(cfg, messages, schema)
            else:
                # No paid API key configured: fall back to local writer (llama.cpp) so production never stalls
                fallback_row = conn.execute("SELECT value->'writer' FROM settings WHERE key='llm'").fetchone()
                fb = fallback_row[0] if fallback_row and fallback_row[0] else None
                if not fb or not fb.get("base_url"):
                    raise RuntimeError(f"{cfg.get('api_key_env', 'ANTHROPIC_API_KEY')} is not set and no local writer fallback is configured")
                log.warning("Role %s has no API key; falling back to local writer (%s)", role, fb.get("model"))
                model_used = fb["model"]
                text, tin, tout, provider = _openai(fb, messages, max_tokens, temperature, schema)
        elif cfg.get("provider") == "cli_bridge" and not cfg.get("base_url"):
            fallback_row = conn.execute("SELECT value->'writer' FROM settings WHERE key='llm'").fetchone()
            fb = fallback_row[0] if fallback_row and fallback_row[0] else None
            if not fb or not fb.get("base_url"):
                raise RuntimeError("CLI bridge unavailable and no local writer fallback is configured")
            model_used = fb["model"]
            text, tin, tout, provider = _openai(fb, messages, max_tokens, temperature, schema)
        else:
            text, tin, tout, provider = _openai(cfg, messages, max_tokens, temperature, schema)
    secs = time.time() - t0
    cost = 0.0 if provider in ("claude-code-cli", "agy-cli", "cli-bridge") else (
        tin / 1000 * cfg.get("usd_per_1k_input", 0) + tout / 1000 * cfg.get("usd_per_1k_output", 0)
    )
    conn.execute("INSERT INTO ai_usage (production_id, provider, model, task, input_tokens, output_tokens, seconds, cost_usd) "
                 "VALUES (%s,%s,%s,%s,%s,%s,%s,%s)",
                 (production_id, provider, model_used, task or role, tin, tout, round(secs, 2), round(cost, 4)))
    if production_id and cost:
        conn.execute("UPDATE productions SET cost_usd = cost_usd + %s WHERE id=%s", (cost, production_id))
    if isinstance(text, Exception):
        conn.commit()
        raise text
    return text, {"input_tokens": tin, "output_tokens": tout, "seconds": round(secs, 1), "cost_usd": cost, "provider": provider, "model": model_used}
