"""Claude through the Claude Code CLI on your own login, for commands you run yourself when there is no API key."""
import json, os, subprocess, tempfile, time


def complete(conn, role, messages, schema=None, **_):
    """Same signature shape as llm.complete: (conn, role, messages, schema=...) -> (json text, usage)."""
    system, prompt = messages[0]["content"], "\n\n".join(m["content"] for m in messages[1:])
    env = {k: v for k, v in os.environ.items() if not k.startswith(("ANTHROPIC_", "CLAUDE"))}
    t0 = time.time()
    with tempfile.TemporaryDirectory() as empty:  # away from this repo and its instructions
        r = subprocess.run(["claude", "-p", "--model", "claude-opus-5-5", "--effort", "medium", "--safe-mode", "--tools", "",
                            "--strict-mcp-config", "--no-session-persistence", "--system-prompt", system,
                            "--json-schema", json.dumps(schema), "--output-format", "json"],
                           input=prompt, cwd=empty, env=env, capture_output=True, text=True, timeout=600)
    d = json.loads(r.stdout or "{}")
    if r.returncode or d.get("is_error") or "structured_output" not in d:
        raise RuntimeError(f"claude -p failed: {d.get('result') or r.stderr[-500:]}")
    u = d.get("usage") or {}
    tokens_in = sum(u.get(k) or 0 for k in ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens"))
    return json.dumps(d["structured_output"]), {"seconds": round(time.time() - t0, 1), "cost_usd": 0,
                                                "input_tokens": tokens_in, "output_tokens": u.get("output_tokens") or 0}
