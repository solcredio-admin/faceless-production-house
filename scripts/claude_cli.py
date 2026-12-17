"""Local subscription CLI runner for the Mac worker: Claude Pro (`claude -p`) with automatic failover to Antigravity (`agy -p`).

Both CLIs run on the owner's installed local logins with zero API keys. When Claude hits a usage/rate limit
(or fails/is unavailable), requests automatically fail over to `agy` and remember a cooldown window so
subsequent jobs go straight to `agy` until Claude's window recovers.

Env controls (optional, set in worker/mac/.env or emeruth host env):
  LLM_CLI_ORDER=roundrobin   # default: alternate claude <-> agy per call; also supports 'claude,agy' or 'agy,claude'
  CLAUDE_MODEL=claude-opus-5-5
  AGY_MODEL=gemini-4-neon-medium
  CLAUDE_COOLDOWN_S=900      # seconds to route straight to backup after a limit hit (default 15 min)
  CLI_FALLBACK=always        # 'always' (default), 'limit' (only on rate/quota limits), or 'off'
"""
import itertools, json, logging, os, re, shutil, subprocess, tempfile, time
from pathlib import Path

log = logging.getLogger("llm-cli")

DEFAULT_CLAUDE_MODEL = "claude-opus-5-5"
DEFAULT_AGY_MODEL = "gemini-4-neon-medium"
DEFAULT_COOLDOWN_S = 900

LIMIT_RE = re.compile(
    r"rate.?limit|usage.?limit|weekly.?limit|daily.?limit|hit your .{0,20}limit|quota|overloaded|"
    r"too many requests|\b429\b|\b529\b|capacity|exhausted|try again (?:in|later|after)|credit|limit reached",
    re.I,
)

_cooldown_until = {"claude": 0.0, "agy": 0.0}
_rr = itertools.cycle(("claude", "agy"))


def _find_bin(name, env_var):
    override = os.environ.get(env_var)
    if override:
        return override
    found = shutil.which(name)
    if found:
        return found
    for candidate in (Path.home() / ".local/bin" / name, Path("/opt/homebrew/bin") / name, Path("/usr/local/bin") / name):
        if candidate.is_file() and os.access(candidate, os.X_OK):
            return str(candidate)
    return name


def is_limit_error(text):
    """True when CLI stdout/stderr looks like a subscription quota, rate limit, or overload error."""
    return bool(LIMIT_RE.search(text or ""))


def _provider_order():
    raw = os.environ.get("LLM_CLI_ORDER", "roundrobin").strip().lower()
    if raw == "roundrobin":
        first = next(_rr)
        return [first, "agy" if first == "claude" else "claude"]
    order = [p.strip() for p in raw.split(",") if p.strip() in ("claude", "agy")]
    return order or ["claude", "agy"]


def _parse_json_line(stdout):
    text = (stdout or "").strip()
    if not text:
        return {}
    try:
        return json.loads(text)
    except ValueError:
        # Some CLIs emit progress or warning lines before the final JSON object.
        for line in reversed(text.splitlines()):
            line = line.strip()
            if line.startswith("{") and line.endswith("}"):
                try:
                    return json.loads(line)
                except ValueError:
                    continue
        return {}


def _run_claude(system, prompt, schema, timeout=600):
    exe = _find_bin("claude", "CLAUDE_BIN")
    model = os.environ.get("CLAUDE_MODEL") or DEFAULT_CLAUDE_MODEL
    env = {k: v for k, v in os.environ.items() if not k.startswith(("ANTHROPIC_", "CLAUDE"))}
    t0 = time.time()
    cmd = [exe, "-p", "--model", model, "--effort", "medium", "--safe-mode", "--tools", "",
           "--strict-mcp-config", "--no-session-persistence", "--system-prompt", system, "--output-format", "json"]
    if schema is not None:
        cmd += ["--json-schema", json.dumps(schema)]
    with tempfile.TemporaryDirectory() as empty:  # away from this repo and its instructions
        r = subprocess.run(cmd, input=prompt, cwd=empty, env=env, capture_output=True, text=True, timeout=timeout)
    d = _parse_json_line(r.stdout)
    err_detail = str(d.get("result") or d.get("error") or r.stderr or r.stdout)[-500:]
    if schema is not None:
        if r.returncode or d.get("is_error") or "structured_output" not in d:
            raise RuntimeError(f"claude -p failed: {err_detail}")
        out_text = json.dumps(d["structured_output"])
    else:
        if r.returncode or d.get("is_error") or "result" not in d:
            raise RuntimeError(f"claude -p failed: {err_detail}")
        out_text = d["result"]
    u = d.get("usage") or {}
    tokens_in = sum(u.get(k) or 0 for k in ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens"))
    return out_text, {"provider": "claude-code-cli", "model": model, "seconds": round(time.time() - t0, 1),
                      "cost_usd": 0, "input_tokens": tokens_in, "output_tokens": u.get("output_tokens") or 0}


def _run_agy(system, prompt, schema, timeout=600):
    exe = _find_bin("agy", "AGY_BIN")
    model = os.environ.get("AGY_MODEL") or DEFAULT_AGY_MODEL
    t0 = time.time()
    full_prompt = f"{system}\n\n---\n\n{prompt}" if system else prompt
    with tempfile.TemporaryDirectory() as empty:  # away from this repo and its instructions
        cmd = [exe, "--model", model, "--disable-slash-commands", "--output-format", "json", "--print-timeout", f"{int(timeout)}s"]
        if schema is not None:
            schema_file = Path(empty) / "schema.json"
            schema_file.write_text(json.dumps(schema))
            cmd += ["--json-schema", str(schema_file)]
        cmd += ["-p", full_prompt]
        r = subprocess.run(cmd, cwd=empty, env=dict(os.environ), capture_output=True, text=True, timeout=timeout + 30)
    d = _parse_json_line(r.stdout)
    err_detail = str(d.get("error") or d.get("response") or r.stderr or r.stdout)[-500:]
    if r.returncode or d.get("status") not in (None, "SUCCESS"):
        raise RuntimeError(f"agy -p failed: {err_detail}")
    if schema is not None:
        if "structured_output" in d and d["structured_output"] is not None:
            out_text = json.dumps(d["structured_output"])
        elif isinstance(d.get("response"), str):
            # Fallback if structured_output was embedded directly in response JSON text.
            raw = d["response"].strip()
            match = re.search(r"\{.*\}", raw, re.S)
            if not match:
                raise RuntimeError(f"agy -p missing structured_output: {err_detail}")
            out_text = json.dumps(json.loads(match.group(0)))
        else:
            raise RuntimeError(f"agy -p missing structured_output: {err_detail}")
    else:
        out_text = str(d.get("response") or "")
    u = d.get("usage") or {}
    return out_text, {"provider": "agy-cli", "model": model, "seconds": round(time.time() - t0, 1),
                      "cost_usd": 0, "input_tokens": int(u.get("input_tokens") or 0),
                      "output_tokens": int(u.get("output_tokens") or 0)}


RUNNERS = {"claude": _run_claude, "agy": _run_agy}


def is_killed():
    """Local hard kill switch via env (`CLI_KILL_SWITCH=1`) or marker file (`~/.fphouse-cli-off`)."""
    if os.environ.get("CLI_KILL_SWITCH", "").strip().lower() in ("1", "true", "yes", "on"):
        return True
    return (Path.home() / ".fphouse-cli-off").exists()


def complete(conn, role, messages, schema=None, **kw):
    """Same signature shape as llm.complete: (conn, role, messages, schema=...) -> (json text, usage).

    Tries providers in LLM_CLI_ORDER (default roundrobin). When one hits a subscription limit, it enters
    a temporary cooldown and subsequent calls go straight to the healthy backup subscription.
    """
    if is_killed():
        raise RuntimeError("CLI subscription kill switch is active (Claude/Agy disabled)")
    system = messages[0]["content"] if messages and messages[0].get("role") == "system" else ""
    body_msgs = messages[1:] if system else messages
    prompt = "\n\n".join(m["content"] for m in body_msgs)
    timeout = int(kw.get("timeout", 600))
    fallback_mode = os.environ.get("CLI_FALLBACK", "always").strip().lower()
    cooldown_s = float(os.environ.get("CLAUDE_COOLDOWN_S", DEFAULT_COOLDOWN_S))

    order = _provider_order()
    now = time.monotonic()
    # Move any provider currently in rate-limit cooldown to the back of the queue (still tried last if all else fails).
    active = [p for p in order if _cooldown_until.get(p, 0.0) <= now]
    cooling = [p for p in order if _cooldown_until.get(p, 0.0) > now]
    plan = active + cooling
    if fallback_mode == "off":
        plan = plan[:1]

    errors = []
    for i, name in enumerate(plan):
        try:
            out, usage = RUNNERS[name](system, prompt, schema, timeout=timeout)
            _cooldown_until[name] = 0.0  # healthy again
            if i > 0:
                log.info("LLM CLI succeeded via failover provider %s (%s)", name, usage["model"])
            return out, usage
        except (OSError, subprocess.SubprocessError, RuntimeError, ValueError) as e:
            msg = str(e)
            errors.append(f"{name}: {msg}")
            limited = is_limit_error(msg)
            if limited:
                _cooldown_until[name] = time.monotonic() + cooldown_s
                log.warning("%s hit usage/rate limit (cooling down %.0fs); failing over if backup exists: %s", name, cooldown_s, msg[:200])
            else:
                log.warning("%s failed: %s", name, msg[:200])
            if fallback_mode == "limit" and not limited:
                raise
            if i + 1 < len(plan):
                continue
    raise RuntimeError(" ; ".join(errors))
