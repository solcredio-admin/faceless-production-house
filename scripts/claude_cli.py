"""Subscription CLI runner for the server bridge and the Mac worker: Antigravity (`agy -p`) first, then Claude (`claude -p`).

Both CLIs run on the owner's installed local logins with zero API keys. There are two lanes, tried in this order: agy's
Gemini models, then Claude's own CLI. Agy's Claude/GPT quota is too small to be useful and is not used. A lane is used only while its 5-hour
window has room and its weekly use is within pace, so the week's quota lasts the week. When no lane is open,
BudgetExhausted says when the next one opens; nothing of lower quality is used instead.

Env controls (optional, set in worker/mac/.env or emeruth host env):
  LLM_CLI_ORDER=agy,claude   # default; also supports 'claude,agy', one name alone, or 'roundrobin'
  AGY_MODEL, CLAUDE_MODEL                  # unset: the model chosen in that CLI's own settings
  AGY_MODEL_LIGHT, CLAUDE_MODEL_LIGHT      # the same for menial tasks (tier="light")
  CLAUDE_COOLDOWN_S=900      # seconds a lane stays closed after a limit error (default 15 min)
  CLI_FALLBACK=always        # 'always' (default), 'limit' (only on rate/quota limits), or 'off'
"""
import itertools, json, logging, os, re, shutil, subprocess, tempfile, threading, time
from datetime import datetime, timezone
from pathlib import Path

log = logging.getLogger("llm-cli")

LANES = {"agy-gemini": "Agy (Gemini)", "claude": "Claude"}
MODEL_ENV = {"agy-gemini": "AGY_MODEL", "claude": "CLAUDE_MODEL"}
# One known weekly reset of each lane (Thursday 7:30 and Friday 10:00 in Manila), for when the CLI has not reported one.
WEEKLY_RESET = {"agy-gemini": datetime(2027, 1, 6, 23, 30, tzinfo=timezone.utc).timestamp(),
                "claude": datetime(2027, 1, 1, 2, 0, tzinfo=timezone.utc).timestamp()}
DEFAULT_ORDER = "agy,claude"
DEFAULT_COOLDOWN_S = 900
WEEK_S = 7 * 86400
FIVE_HOUR_MAX = 0.97      # 3 % is kept so a call that is already running can finish
WEEKLY_HEADROOM, WEEKLY_MAX = 0.10, 0.98
AGY_USAGE_TTL_S = 120
# Claude has no usage command: its last reading is kept beside this file so a restart of the bridge keeps it.
CLAUDE_USAGE_FILE = Path(__file__).resolve().parent / "claude_usage.json"

LIMIT_RE = re.compile(
    r"rate.?limit|usage.?limit|weekly.?limit|daily.?limit|hit your .{0,20}limit|quota|overloaded|"
    r"too many requests|\b429\b|\b529\b|capacity|exhausted|try again (?:in|later|after)|credit|limit reached",
    re.I,
)

_lock = threading.Lock()   # the bridge answers several requests at once
_cooldown_until = {}       # lane: unix time
_agy_usage = {"at": 0.0, "lanes": {}}
_rr = itertools.cycle(("agy", "claude"))


class BudgetExhausted(RuntimeError):
    """No lane is open. retry_at: when the first one opens again."""
    def __init__(self, retry_at):
        self.retry_at = datetime.fromtimestamp(retry_at, timezone.utc)
        super().__init__(f"subscription budget is used up until {self.retry_at.isoformat(timespec='seconds')}")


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


def _lane_order():
    raw = os.environ.get("LLM_CLI_ORDER", DEFAULT_ORDER).strip().lower()
    if raw == "roundrobin":
        first = next(_rr)
        order = [first, "agy" if first == "claude" else "claude"]
    else:
        order = [p.strip() for p in raw.split(",") if p.strip() in ("claude", "agy")] or DEFAULT_ORDER.split(",")
    return [lane for p in order for lane in (("agy-gemini",) if p == "agy" else ("claude",))]


def _model(lane, tier):
    """None: the CLI's own default."""
    env = MODEL_ENV[lane]
    return (tier == "light" and os.environ.get(f"{env}_LIGHT")) or os.environ.get(env) or None


# ---------- budget ----------

def _read_agy_usage():
    """{lane: {"5h"|"weekly": {"used", "resets_at"}}}. A failed reading keeps the last one: its windows still end at their reset."""
    with _lock:
        if time.time() - _agy_usage["at"] < AGY_USAGE_TTL_S:
            return _agy_usage["lanes"]
        try:
            r = subprocess.run([_find_bin("agy", "AGY_BIN"), "usage", "--output-format", "json"], env=dict(os.environ),
                               capture_output=True, text=True, timeout=30)
            lanes = {}
            for group in json.loads(r.stdout)["command"]["data"]["groups"]:
                for b in group["buckets"]:
                    lane = {"gemini": "agy-gemini"}.get(b["id"].split("-")[0])
                    reset = b.get("reset_time")
                    left = b.get("remaining_fraction", 0 if reset else None)  # a zero may be left out of the reply
                    if lane and left is not None:
                        lanes.setdefault(lane, {})[b["window"]] = {
                            "used": round(1 - left, 4), "resets_at": datetime.fromisoformat(reset).timestamp() if reset else None}
            _agy_usage["lanes"] = lanes
        except (OSError, subprocess.SubprocessError, ValueError, KeyError, TypeError, AttributeError) as e:
            log.warning("agy usage could not be read: %s", str(e)[:200])
        _agy_usage["at"] = time.time()
        return _agy_usage["lanes"]


def _read_claude_usage():
    try:
        return json.loads(CLAUDE_USAGE_FILE.read_text())
    except (OSError, ValueError):
        return {}


def _keep_claude_usage(events):
    """Remember the rate limit events of one `claude` run."""
    names, seen = {"five_hour": "5h", "seven_day": "weekly"}, {}
    for e in events:
        info = e.get("rate_limit_info") or {}
        for key, w in (info.get("unifiedWindows") or {}).items():
            if key in names and w.get("utilization") is not None:
                seen[names[key]] = {"used": w["utilization"], "resets_at": w.get("resetsAt")}
        if info.get("status") == "rejected" and info.get("rateLimitType") in names:
            seen[names[info["rateLimitType"]]] = {"used": 1.0, "resets_at": info.get("resetsAt")}
    if not seen:
        return
    with _lock:
        try:
            tmp = CLAUDE_USAGE_FILE.with_suffix(".tmp")
            tmp.write_text(json.dumps({**_read_claude_usage(), **seen}))
            tmp.replace(CLAUDE_USAGE_FILE)
        except OSError as e:
            log.warning("Claude's usage could not be saved: %s", e)


def _lane_state(lane, windows, now):
    """{"id", "name", "open", "why", "opens_at", "windows"}; times are unix times. A window without a reading counts as unused."""
    shown, closed = {}, []   # closed: (opens again at, why)
    later = now + DEFAULT_COOLDOWN_S   # for a full window that does not say when it resets
    for key in ("5h", "weekly"):
        w = windows.get(key) or {"used": 0.0, "resets_at": None}
        if w["resets_at"] and w["resets_at"] <= now:
            w = {"used": 0.0, "resets_at": None}
        if key == "weekly" and not w["resets_at"]:
            w = {**w, "resets_at": now + ((WEEKLY_RESET[lane] - now) % WEEK_S or WEEK_S)}
        shown[key] = dict(w)
    five, week = shown["5h"], shown["weekly"]
    if five["used"] >= FIVE_HOUR_MAX:
        closed.append((five["resets_at"] or later, "5h limit"))
    start = week["resets_at"] - WEEK_S if week["resets_at"] else None
    week["pace"] = round(min(max(now - start, 0) / WEEK_S + WEEKLY_HEADROOM, WEEKLY_MAX), 4) if start else None
    if week["used"] > (WEEKLY_MAX if start is None else week["pace"]):
        # the minute covers rounding, so the lane really is open at that time
        catches_up = start + (week["used"] - WEEKLY_HEADROOM) * WEEK_S + 60 if start and week["used"] <= WEEKLY_MAX else None
        closed.append((min(catches_up, week["resets_at"]) if catches_up else week["resets_at"] or later, "weekly pace"))
    if _cooldown_until.get(lane, 0) > now:
        closed.append((_cooldown_until[lane], "cooldown"))
    opens_at, why = max(closed) if closed else (now, "ok")
    return {"id": lane, "name": LANES[lane], "open": not closed, "why": why, "opens_at": opens_at, "windows": shown}


def _lane_states(lanes):
    agy = _read_agy_usage() if any(x != "claude" for x in lanes) else {}
    claude, now = _read_claude_usage(), time.time()
    return [_lane_state(x, claude if x == "claude" else agy.get(x, {}), now) for x in lanes]


def _next_open(states):
    return min((s["opens_at"] for s in states if not s["open"]), default=time.time() + DEFAULT_COOLDOWN_S)


def usage():
    """What the dashboard shows: every lane in use, its windows and when work can go on."""
    iso = lambda t: datetime.fromtimestamp(t, timezone.utc).isoformat(timespec="seconds") if t else None
    wanted = os.environ.get("LLM_CLI_ORDER", DEFAULT_ORDER).lower()
    states = _lane_states([x for x in LANES if wanted == "roundrobin" or x.split("-")[0] in wanted] or list(LANES))
    is_open = any(s["open"] for s in states) and not is_killed()
    return {"checked_at": iso(time.time()), "open": is_open,
            "retry_at": None if is_open or is_killed() else iso(_next_open(states)),
            "lanes": [{**{k: s[k] for k in ("id", "name", "open", "why")},
                       "windows": {k: {**w, "resets_at": iso(w["resets_at"])} for k, w in s["windows"].items()}} for s in states]}


# ---------- runners ----------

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


def _json_lines(stdout):
    """(JSON objects, the other lines) of a stream-json run."""
    events, other = [], []
    for line in (stdout or "").splitlines():
        try:
            d = json.loads(line)
        except ValueError:
            d = None
        if isinstance(d, dict):
            events.append(d)
        elif line.strip():
            other.append(line)
    return events, "\n".join(other)


def _run_claude(system, prompt, schema, model, timeout=600):
    exe = _find_bin("claude", "CLAUDE_BIN")
    env = {k: v for k, v in os.environ.items() if not k.startswith(("ANTHROPIC_", "CLAUDE"))}
    t0 = time.time()
    cmd = [exe, "-p", *(["--model", model] if model else []), "--effort", "medium", "--safe-mode", "--tools", "",
           "--strict-mcp-config", "--no-session-persistence", "--system-prompt", system,
           "--output-format", "stream-json", "--verbose"]  # only the stream carries the rate limit events
    if schema is not None:
        cmd += ["--json-schema", json.dumps(schema)]
    with tempfile.TemporaryDirectory() as empty:  # away from this repo and its instructions
        r = subprocess.run(cmd, input=prompt, cwd=empty, env=env, capture_output=True, text=True, timeout=timeout)
    events, plain = _json_lines(r.stdout)
    _keep_claude_usage(events)
    d = next((e for e in reversed(events) if e.get("type") == "result"), {})
    # never the raw stream: its "rate_limit_event" lines would read as a limit error
    err_detail = str(d.get("result") or d.get("error") or r.stderr or plain or f"exit code {r.returncode} and no result")[-500:]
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
    return out_text, {"provider": "claude-code-cli", "model": model or "default", "seconds": round(time.time() - t0, 1),
                      "cost_usd": 0, "input_tokens": tokens_in, "output_tokens": u.get("output_tokens") or 0}


def _run_agy(system, prompt, schema, model, timeout=600):
    exe = _find_bin("agy", "AGY_BIN")
    t0 = time.time()
    full_prompt = f"{system}\n\n---\n\n{prompt}" if system else prompt
    with tempfile.TemporaryDirectory() as empty:  # away from this repo and its instructions
        cmd = [exe, *(["--model", model] if model else []), "--disable-slash-commands", "--output-format", "json", "--print-timeout", f"{int(timeout)}s"]
        if schema is not None:
            schema_file = Path(empty) / "schema.json"
            schema_file.write_text(json.dumps(schema))
            cmd += ["--json-schema", str(schema_file)]
        cmd += ["-p", full_prompt]
        r = subprocess.run(cmd, cwd=empty, env=dict(os.environ), capture_output=True, text=True, timeout=timeout + 5)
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
    return out_text, {"provider": "agy-cli", "model": model or "default", "seconds": round(time.time() - t0, 1),
                      "cost_usd": 0, "input_tokens": int(u.get("input_tokens") or 0),
                      "output_tokens": int(u.get("output_tokens") or 0)}


def is_killed():
    """Local hard kill switch via env (`CLI_KILL_SWITCH=1`) or marker file (`~/.fphouse-cli-off`)."""
    if os.environ.get("CLI_KILL_SWITCH", "").strip().lower() in ("1", "true", "yes", "on"):
        return True
    return (Path.home() / ".fphouse-cli-off").exists()


def complete(conn, role, messages, schema=None, tier="full", **kw):
    """Same signature shape as llm.complete: (conn, role, messages, schema=...) -> (json text, usage).

    Uses the first open lane; another failure than a limit goes on to the next open one. tier="light" picks the small models.
    Raises BudgetExhausted when no lane is open.
    """
    if is_killed():
        raise RuntimeError("CLI subscription kill switch is active (Claude/Agy disabled)")
    system = messages[0]["content"] if messages and messages[0].get("role") == "system" else ""
    body_msgs = messages[1:] if system else messages
    prompt = "\n\n".join(m["content"] for m in body_msgs)
    timeout = int(kw.get("timeout", 600))
    fallback_mode = os.environ.get("CLI_FALLBACK", "always").strip().lower()
    cooldown_s = float(os.environ.get("CLAUDE_COOLDOWN_S", DEFAULT_COOLDOWN_S))

    order = _lane_order()
    plan = [s["id"] for s in _lane_states(order) if s["open"]]
    if fallback_mode == "off":
        plan = plan[:1]

    errors, all_limited, deadline = [], True, time.time() + timeout   # shared by all lanes: the caller stops listening then
    for i, lane in enumerate(plan):
        left = deadline - time.time()
        if i and left < 30:
            break
        try:
            run = _run_claude if lane == "claude" else _run_agy
            out, used = run(system, prompt, schema, _model(lane, tier), timeout=left)
            _cooldown_until.pop(lane, None)  # healthy again
            if i > 0:
                log.info("LLM CLI succeeded via failover lane %s (%s)", lane, used["model"])
            return out, used
        except (OSError, subprocess.SubprocessError, RuntimeError, ValueError) as e:
            msg = str(e)
            errors.append(f"{lane}: {msg}")
            hung = isinstance(e, subprocess.TimeoutExpired)
            limited = not hung and is_limit_error(msg)  # a timeout quotes the whole prompt
            all_limited = all_limited and limited
            if limited:
                _cooldown_until[lane] = time.time() + cooldown_s
                _agy_usage["at"] = 0.0  # read again: the last reading missed this
                log.warning("%s hit usage/rate limit (cooling down %.0fs); failing over if another lane is open: %s", lane, cooldown_s, msg[:200])
            else:
                if hung:   # the next request starts with another lane
                    _cooldown_until[lane] = time.time() + cooldown_s
                log.warning("%s failed: %s", lane, msg[:200])
            if fallback_mode == "limit" and not limited:
                raise
    if all_limited:  # also when nothing was open to begin with
        raise BudgetExhausted(_next_open(_lane_states(order)))
    raise RuntimeError(" ; ".join(errors))
