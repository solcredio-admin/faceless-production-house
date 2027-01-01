"""AI provider abstraction. One function: the host-side `agy`/`claude` CLI bridge (`CLI_BRIDGE_URL`) whenever it is
configured. When the subscriptions are used up or the bridge is away it raises BudgetWait and production waits: nothing of
lower quality takes over. Without a bridge (tests, development) settings.llm names the provider of a role: any
OpenAI-compatible endpoint, or Claude through the Anthropic SDK.

Every call is logged to ai_usage with tokens, seconds and cost.
"""
import http.client, json, logging, os, time, urllib.error, urllib.request
from datetime import datetime, timedelta, timezone

log = logging.getLogger("llm")

RETRY_MIN = 10   # minutes to wait when nobody can say when the subscriptions are back
LIGHT_TASKS = {"titles", "hooks", "visual_queries", "style_draft", "topic_fit", "category_ideas"}   # menial: the small models do them


class BudgetWait(RuntimeError):
    """No subscription can answer now. Try the job again at retry_at (aware datetime); it is not a failed attempt.
    broken: the CLIs were asked and failed, which may be this very prompt's fault, so such waits are counted (app.postpone)."""
    def __init__(self, why, retry_at=None, broken=False):
        self.broken = broken
        self.retry_at = retry_at or datetime.now(timezone.utc) + timedelta(minutes=RETRY_MIN)
        super().__init__(f"{why}; waiting until {self.retry_at.isoformat(timespec='seconds')}")


def bridge_url():
    return (os.environ.get("CLI_BRIDGE_URL") or "").strip().rstrip("/")


def bridge_call(path, body=None, timeout_s=30):
    """JSON reply of `scripts/cli_bridge.py`; a body makes it a POST."""
    headers = {"Content-Type": "application/json"}
    token = os.environ.get("CLI_BRIDGE_TOKEN") or os.environ.get("WORKER_TOKEN") or ""
    if token:
        headers["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(bridge_url() + path, json.dumps(body).encode() if body is not None else None, headers)
    with urllib.request.urlopen(req, timeout=timeout_s) as r:
        return json.loads(r.read())


def ask(messages, schema=None, tier="full", timeout_s=600):
    """The bridge itself, for callers without a database (the renderer). -> (text, tokens in, tokens out, provider, model)"""
    try:
        d = bridge_call("/complete", {"messages": messages, "schema": schema, "tier": tier, "timeout": int(timeout_s)}, int(timeout_s) + 15)
    except urllib.error.HTTPError as e:
        if e.code == 400:
            raise   # our request is wrong: waiting does not help
        if e.code == 429:
            try:
                retry_at = datetime.fromisoformat(json.loads(e.read())["retry_at"])
            except (OSError, ValueError, KeyError, TypeError):
                retry_at = None
            raise BudgetWait("subscription limits are used up", retry_at) from e
        raise BudgetWait(f"the CLI bridge answered {e.code}: {e.read()[:300].decode(errors='replace')}", broken=e.code == 503) from e
    except (OSError, http.client.HTTPException, ValueError) as e:
        raise BudgetWait(f"the CLI bridge is not reachable ({str(e)[:150]})") from e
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


def cli_subs_enabled(conn):
    """Global kill switch in settings.cli_subs (default True). False stops all Claude/Agy CLI usage."""
    if os.environ.get("CLI_KILL_SWITCH", "").strip().lower() in ("1", "true", "yes", "on"):
        return False
    try:
        row = conn.execute("SELECT value->>'enabled' FROM settings WHERE key='cli_subs'").fetchone()
        return row is None or row[0] != "false"
    except Exception:
        return True


def complete(conn, role, messages, max_tokens=600, production_id=None, task=None, temperature=None, schema=None):
    cfg = conn.execute("SELECT value->%s FROM settings WHERE key='llm'", (role,)).fetchone()[0]
    if not cfg:
        raise RuntimeError(f"no LLM configured for role {role!r} in settings.llm")
    t0 = time.time()
    if bridge_url():
        if not cli_subs_enabled(conn):
            raise BudgetWait("Agy and Claude are switched off in the dashboard")
        text, tin, tout, provider, model_used = ask(
            messages, schema, "light" if task in LIGHT_TASKS else "full", timeout_s=cfg.get("timeout_s", 600))
    else:
        model_used = cfg["model"]
        if cfg.get("provider") == "anthropic":
            text, tin, tout, provider = _anthropic(cfg, messages, schema)
        elif cfg.get("base_url"):
            text, tin, tout, provider = _openai(cfg, messages, max_tokens, temperature, schema)
        else:
            raise RuntimeError(f"set CLI_BRIDGE_URL, or give role {role!r} a base_url in settings.llm")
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
