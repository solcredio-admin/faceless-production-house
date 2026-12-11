"""fph revise / revert / versions: talks to the worker API; the VM does the work. See bin/fph."""
import json, os, re, sys, urllib.error, urllib.request
from pathlib import Path

import claude_cli
import llm

ROOT = Path(__file__).resolve().parent.parent
SCHEMA = {"type": "object", "additionalProperties": False, "required": ["stages", "reason", "note", "cue_edits"],
          "properties": {
              "stages": {"type": "array", "items": {"type": "string", "enum": ["script", "storyboard", "motion", "composite"]}},
              "reason": {"type": "string"}, "note": {"type": "string"},
              "cue_edits": {"type": "array", "items": {
                  "type": "object", "additionalProperties": False, "required": ["op", "cue", "at_s", "to_s"],
                  "properties": {"op": {"type": "string", "enum": ["move", "remove"]},
                                 "cue": {"type": "string", "enum": ["count_up", "callout", "word_pop", "sfx", "vfx"]},
                                 "at_s": {"type": "number"}, "to_s": {"type": "number"}}}}}}
CUE = r"(count[- ]?up|callout|word[- ]?pop|sfx|vfx|sound(?: effect)?)"
WHICH = r"(?:\s+(?:\"([^\"]+)\"|'([^']+)'|(?:at )?([\d.]+)\s*s(?:ec(?:onds)?)?))?"
MOVE = re.compile(rf"^\s*move (?:the )?{CUE}{WHICH}\s+to ([\d.]+)\s*s(?:ec(?:onds)?)?\.?\s*$", re.I)
REMOVE = re.compile(rf"^\s*(?:remove|delete) (?:the )?{CUE}{WHICH}\.?\s*$", re.I)


def direct_edit(instruction):
    """A plan for 'move the count-up to 12.4s' and friends, with no model involved. None for anything else."""
    m, op = MOVE.match(instruction), "move"
    if not m:
        m, op = REMOVE.match(instruction), "remove"
    if not m:
        return None
    cue = m.group(1).lower().replace(" ", "_").replace("-", "_")
    cue = {"countup": "count_up", "wordpop": "word_pop", "sound": "sfx", "sound_effect": "sfx"}.get(cue, cue)
    edit = {"op": op, "cue": cue}
    if m.group(2) or m.group(3):
        edit["label"] = m.group(2) or m.group(3)
    if m.group(4):
        edit["at_s"] = float(m.group(4))
    if op == "move":
        edit["to_s"] = float(m.group(5))
    return {"stages": ["motion"], "reason": "direct cue edit", "note": "", "cue_edits": [edit]}


def settings():
    values = {}
    env = ROOT / "worker" / "mac" / ".env"
    for line in env.read_text().splitlines() if env.exists() else []:
        k, sep, v = line.partition("=")
        if sep and not k.startswith("#"):
            values[k.strip()] = v.strip().strip("\"'")
    values.update({k: os.environ[k] for k in ("WORKER_URL", "WORKER_TOKEN") if os.environ.get(k)})
    if not values.get("WORKER_URL") or not values.get("WORKER_TOKEN"):
        raise SystemExit("set WORKER_URL and WORKER_TOKEN in worker/mac/.env")
    return values["WORKER_URL"].rstrip("/"), values["WORKER_TOKEN"]


def call(method, path, body=None):
    url, token = settings()
    req = urllib.request.Request(url + path, json.dumps(body).encode() if body is not None else None,
                                 {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}, method=method)
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return json.loads(r.read())
    except urllib.error.HTTPError as e:
        detail = e.read().decode(errors="replace")
        try:
            detail = json.loads(detail)["detail"]
        except (ValueError, KeyError):
            pass
        raise SystemExit(f"refused: {detail}")


def ask_claude(instruction, state):
    messages = [{"role": "system", "content": (ROOT / "prompts" / "revise.md").read_text()},
                {"role": "user", "content": json.dumps({"instruction": instruction, "script": state["script"],
                                                        "storyboard": state["storyboard"],
                                                        "storyboard_revisions_possible": state["edit_decisions"]}, ensure_ascii=False)}]
    key = os.environ.get("ANTHROPIC_API_KEY")
    if key:
        text = llm._anthropic({"model": "claude-opus-5-5", "api_key_env": "ANTHROPIC_API_KEY"}, messages, SCHEMA)[0]
        if isinstance(text, Exception):
            raise SystemExit(str(text))
    else:
        text = claude_cli.complete(None, "claude", messages, schema=SCHEMA)[0]
    return json.loads(text)


def confirm(question, yes):
    if yes:
        return
    if not sys.stdin.isatty() or input(f"{question} [y/N] ").strip().lower() not in ("y", "yes"):
        raise SystemExit("nothing changed")


def revise(pid, instruction, yes):
    plan = direct_edit(instruction)
    state = call("GET", f"/projects/{pid}")
    if plan is None:
        plan = ask_claude(instruction, state)
    checked = call("POST", f"/projects/{pid}/revise", {"instruction": instruction, "plan": plan, "check_only": True})
    print(f"{pid} ({state['status']})\n  restart at: {checked['restarts_at']}\n  why: {plan['reason']}")
    if plan.get("note"):
        print(f"  note to that stage: {plan['note']}")
    for e in plan.get("cue_edits", []):
        what = e.get("label") or (f"at {e['at_s']}s" if e.get("at_s") is not None else "")
        print(f"  {e['op']} {e['cue']} {what}" + (f" to {e['to_s']}s" if e["op"] == "move" else ""))
    confirm("Run this revision?", yes)
    done = call("POST", f"/projects/{pid}/revise", {"instruction": instruction, "plan": plan})
    print(f"queued. The previous video is version {done['from_version']} (bin/fph revert {pid} {done['from_version']}).")


def revert(pid, version, yes):
    confirm(f"Put {pid} back to version {version}?", yes)
    done = call("POST", f"/projects/{pid}/revert", {"version": version})
    print(f"restored {', '.join(done['restored']) or 'nothing (already there)'}; it returns to review after QA")


def versions(pid):
    for v in call("GET", f"/projects/{pid}")["versions"]:
        print(f"v{v['version']}  {v.get('note', '')}")
