"""Revisions of a finished video: plan check, apply, content-hashed stage skipping, versions and revert.

Stages a person talks about -> where the pipeline restarts: script, storyboard, motion, composite.
During a revision a pipeline stage whose inputs hash the same as before is skipped (first attempt only, so
self-heal reworks still run). Versions are manifests of artifact ids saved as revisions/v<n>.json; artifact
files are never overwritten, so a revert only points back at them.
"""
import copy, hashlib, json

from psycopg.types.json import Jsonb

from motion_plan import build_plan
from production import db, latest, save_artifact, set_status, style_for

USER_STAGES = ("script", "storyboard", "motion", "composite")
RESTART = {"script": "scripting", "storyboard": "assets", "motion": "animating", "composite": "rendering"}
SETTLED = ("awaiting_review", "rejected", "failed")
# pipeline stage -> the artifacts it reads, and the status after it
INPUTS = {"storyboard": ("script",), "tts": ("script",), "subtitles": ("narration", "script"),
          "assets": ("storyboard", "words"), "animate": ("storyboard", "words"),
          "render": ("storyboard", "words", "narration", "motion", "scene%_video"), "metadata": ("script",)}
NEXT = {"storyboard": "tts", "tts": "subtitles", "subtitles": "assets", "assets": "animating",
        "animate": "rendering", "render": "video_qa", "metadata": "staging"}
CUES = {"count_up": "count_ups", "callout": "callouts", "word_pop": "word_pops", "sfx": "sfx", "vfx": "vfx"}


class Refused(ValueError):
    """The revision cannot be done as asked; the message says why."""


# ---------- hashing and skipping ----------

def input_hash(c, pid, stage):
    parts = []
    for kind in INPUTS[stage]:
        rows = c.execute("SELECT DISTINCT ON (kind) kind, sha256 FROM artifacts WHERE production_id=%s AND kind LIKE %s "
                         "ORDER BY kind, version DESC", (pid, kind)).fetchall()
        parts += [f"{k}:{sha}" for k, sha in rows]
    return hashlib.sha256("\n".join(parts).encode()).hexdigest()


def skip(stage, payload):
    """Called before a pipeline stage runs. Returns a result if the stage can be skipped, else None."""
    pid = payload.get("production_id")
    if stage not in INPUTS or not pid:
        return None
    with db() as c:
        rev = c.execute("SELECT at, detail, id FROM events WHERE entity='production' AND entity_id=%s AND action IN ('revision','revert') "
                        "ORDER BY id DESC LIMIT 1", (pid,)).fetchone()
        if not rev or stage in rev[1].get("forced", []):
            return None
        if c.execute("SELECT 1 FROM events WHERE entity='production' AND entity_id=%s AND id > %s AND action IN ('mac_fallback','auto_rework')",
                     (pid, rev[2])).fetchone():
            return None  # redone another way since (stock footage for Blender): the revision's hashes do not cover that
        runs = c.execute("SELECT count(*) FROM jobs WHERE kind=%s AND payload->>'production_id'=%s AND created_at >= %s",
                         (stage, pid, rev[0])).fetchone()[0]
        status, fmt = c.execute("SELECT status, format FROM productions WHERE id=%s", (pid,)).fetchone()
        if stage == "metadata" and fmt == "long-16x9":
            return None  # an episode's thumbnails are frames of the render and its chapter times follow the narration
        expected = {"storyboard": "storyboard", "tts": "tts", "subtitles": "subtitles", "assets": "assets",
                    "animate": "animating", "render": "rendering", "metadata": "metadata"}[stage]
        if runs > 1 or status != expected or rev[1].get("baseline", {}).get(stage) != input_hash(c, pid, stage):
            return None
        set_status(c, pid, NEXT[stage], {"skipped": stage, "why": "inputs unchanged"}, reopen=True)
        return {"production_id": pid, "skipped": "inputs unchanged"}


# ---------- versions ----------

def manifest(c, pid):
    return {k: i for k, i in c.execute("SELECT DISTINCT ON (kind) kind, id FROM artifacts WHERE production_id=%s AND kind<>'version' "
                                       "ORDER BY kind, version DESC", (pid,)).fetchall()}


def versions(c, pid):
    rows = c.execute("SELECT version, path, meta FROM artifacts WHERE production_id=%s AND kind='version' ORDER BY version", (pid,)).fetchall()
    return [{"version": v, "path": p, **m} for v, p, m in rows]


def snapshot(c, pid, note=""):
    """Number the current state, unless it already is the newest version."""
    now, seen = manifest(c, pid), versions(c, pid)
    for old in reversed(seen):
        if old["artifacts"] == now:
            return old["version"]
    data = {"artifacts": now, "note": note}
    return save_artifact(c, pid, "version", "revisions/v{v}.json", data, data)[1]


# ---------- cue edits ----------

def _label(cue):
    return (cue.get("text") or cue.get("word") or cue.get("kind") or "").strip(".,;:!?").lower()


def apply_cue_edits(board, edits):
    """A new board with cues moved or removed. Pure. edits: [{op, cue, label?, at_s?, to_s?}]"""
    if board.get("version") != 2:
        raise Refused("this video has no timed cues (its storyboard predates edit decisions)")
    board = copy.deepcopy(board)
    for e in edits:
        key = CUES.get(e.get("cue"))
        if not key or e.get("op") not in ("move", "remove"):
            raise Refused(f"unsupported cue edit {e}")
        found = []
        for sc in board["scenes"]:
            holder = sc if key in ("sfx", "vfx") else sc["motion"]
            found += [(holder[key], cue) for cue in holder[key]]
        if e.get("label"):
            found = [f for f in found if _label(f[1]) == e["label"].strip().lower()]
        if e.get("at_s") is not None:
            found = sorted((f for f in found if abs(f[1]["at_s"] - e["at_s"]) <= 0.6), key=lambda f: abs(f[1]["at_s"] - e["at_s"]))[:1]
        if len(found) != 1:
            all_of = [f"{_label(c)!r} at {c['at_s']}s" for sc in board["scenes"] for c in (sc if key in ("sfx", "vfx") else sc["motion"])[key]]
            raise Refused(f"which {e['cue']}? say its time or word. There are: {', '.join(all_of) or 'none'}")
        holder_list, cue = found[0]
        holder_list.remove(cue)
        if e["op"] == "move":
            to = e.get("to_s")
            scene = next((s for s in board["scenes"] if to is not None and s["start_s"] <= to < s["end_s"]), None)
            if not scene:
                raise Refused(f"{to}s is outside the video")
            (scene if key in ("sfx", "vfx") else scene["motion"])[key].append({**cue, "at_s": round(to, 3)})
    return board


def check_shown(board, edits, words, audio_s, style_id):
    """The renderers draw one graphic at a time and keep the hook clear: refuse a move that would be dropped."""
    plan = build_plan(style_id, board, words, audio_s)
    for e in edits:
        if e["op"] == "move" and e["cue"] in ("count_up", "callout", "word_pop"):
            drawn = plan["counters"] if e["cue"] == "count_up" else plan["callouts"]
            if not any(abs(d["start"] - e["to_s"]) < 0.01 for d in drawn):
                raise Refused(f"a {e['cue']} at {e['to_s']}s would not be shown: it overlaps the hook or another graphic")


# ---------- state, apply, revert ----------

def _locked(c, pid):
    row = c.execute("SELECT status, channel_id FROM productions WHERE id=%s FOR UPDATE", (pid,)).fetchone()
    if not row:
        raise Refused(f"no project {pid}")
    status, channel = row
    if status not in SETTLED:
        raise Refused(f"{pid} is {status}; revise or revert once it is waiting for review, rejected or failed")
    if c.execute("SELECT 1 FROM jobs WHERE payload->>'production_id'=%s AND status='running' AND kind<>'bot_review'", (pid,)).fetchone():
        raise Refused(f"{pid} has a job running; try again shortly")
    return status, channel


def state(c, pid):
    """What the planner reads: the project's stage outputs."""
    row = c.execute("SELECT status FROM productions WHERE id=%s", (pid,)).fetchone()
    if not row:
        raise Refused(f"no project {pid}")
    out = {"project": pid, "status": row[0], "versions": versions(c, pid),
           "edit_decisions": bool(c.execute("SELECT value->>'edit_decisions' FROM settings WHERE key='content'").fetchone()[0] == "true")}
    for kind in ("script", "storyboard"):
        try:
            text = latest(c, pid, kind)[0].read_text()
            out[kind] = json.loads(text) if kind == "storyboard" else text
        except RuntimeError:
            out[kind] = None
    return out


def check_plan(plan):
    stages = plan.get("stages") or []
    if not stages or set(stages) - set(USER_STAGES):
        raise Refused(f"stages must be a non-empty choice of {', '.join(USER_STAGES)}")
    if plan.get("cue_edits") and "motion" not in stages:
        raise Refused("cue edits belong to the motion stage")
    first = min(stages, key=USER_STAGES.index)
    if first == "motion" and not plan.get("cue_edits"):
        raise Refused("a motion revision needs cue edits")
    return first


def _new_board(c, pid, plan, first):
    """The storyboard this revision writes, if any."""
    board = json.loads(latest(c, pid, "storyboard")[0].read_text())
    if first == "motion":
        board = apply_cue_edits(board, plan["cue_edits"])
        words = json.loads(latest(c, pid, "words")[0].read_text())
        check_shown(board, plan["cue_edits"], words, float(latest(c, pid, "narration")[1]["duration_s"]),
                    style_for(c, pid))
        return board
    if first == "storyboard":
        if c.execute("SELECT value->>'edit_decisions' FROM settings WHERE key='content'").fetchone()[0] != "true":
            raise Refused("storyboard revisions need settings.content.edit_decisions on")
        board.pop("words_sha", None)  # makes the assets stage ask the editor again
        return {**board, "revision_note": plan.get("note", "")}


def apply(c, pid, instruction, plan, actor="owner"):
    status, channel = _locked(c, pid)
    first = check_plan(plan)
    board = _new_board(c, pid, plan, first)  # refuses before anything is changed
    before = snapshot(c, pid, f"before: {instruction}"[:200])
    baseline = {stage: input_hash(c, pid, stage) for stage in INPUTS}
    forced = {"storyboard": ["assets"], "composite": ["render"]}.get(first, [])
    if board:
        save_artifact(c, pid, "storyboard", "storyboard/storyboard-v{v}.json", board, {"revision": instruction[:200]})
    if first == "script":  # the script stage reads the newest 'revise' note, and lessons learn from it
        c.execute("INSERT INTO feedback (production_id, channel_id, decision, notes, reviewer, stage) VALUES (%s,%s,'revise',%s,%s,%s)",
                  (pid, channel, plan.get("note") or instruction, actor, status))
        forced = []
    c.execute("UPDATE jobs SET status='failed' WHERE status IN ('dead','queued') AND payload->>'production_id'=%s", (pid,))
    c.execute("INSERT INTO events (actor, entity, entity_id, action, detail) VALUES (%s,'production',%s,'revision',%s)",
              (actor, pid, Jsonb({"instruction": instruction, "plan": plan, "from_version": before, "baseline": baseline, "forced": forced})))
    set_status(c, pid, RESTART[first], {"revision": instruction[:200]}, reopen=True)
    return {"project": pid, "from_version": before, "restarts_at": first}


def revert(c, pid, version, actor="owner"):
    _locked(c, pid)
    target = next((v for v in versions(c, pid) if v["version"] == version), None)
    if not target:
        raise Refused(f"{pid} has no version {version}")
    before = snapshot(c, pid, f"before revert to v{version}")
    current = manifest(c, pid)
    baseline = {stage: input_hash(c, pid, stage) for stage in ("metadata",)}
    restored = []
    for kind, artifact in target["artifacts"].items():
        if current.get(kind) != artifact:  # a new row pointing at the old file; nothing is overwritten
            c.execute("INSERT INTO artifacts (production_id, kind, version, path, sha256, meta) "
                      "SELECT production_id, kind, (SELECT max(version)+1 FROM artifacts WHERE production_id=%s AND kind=%s), path, sha256, meta "
                      "FROM artifacts WHERE id=%s AND production_id=%s", (pid, kind, artifact, pid))
            restored.append(kind)
    c.execute("UPDATE jobs SET status='failed' WHERE status IN ('dead','queued') AND payload->>'production_id'=%s", (pid,))
    c.execute("INSERT INTO events (actor, entity, entity_id, action, detail) VALUES (%s,'production',%s,'revert',%s)",
              (actor, pid, Jsonb({"to_version": version, "from_version": before, "restored": restored, "baseline": baseline})))
    set_status(c, pid, "video_qa", {"reverted_to": version}, reopen=True)  # re-checked, re-staged, back in the review queue
    return {"project": pid, "reverted_to": version, "restored": restored}


# Conditions on productions p: a person stepped in after the bot last acted, so the bot leaves the video to them.
TOUCHED_BY_PERSON = ("e.action IN ('revert','manual_review_reopened','review_revise','review_approve','review_reject') "
                     "OR (e.action='revision' AND e.actor<>'quality-bot')")
# The bot's own repair came back as the very file it already rejected: nothing would ever look at the video again.
REPAIR_CHANGED_NOTHING = (
    "(EXISTS (SELECT 1 FROM bot_reviews br WHERE br.production_id=p.id AND br.decision='reject' AND br.render_sha256=("
    "SELECT a.sha256 FROM artifacts a WHERE a.production_id=p.id AND a.kind='render' ORDER BY a.version DESC LIMIT 1)) "
    "AND (SELECT e.action FROM events e WHERE e.entity='production' AND e.entity_id=p.id "
    f"AND (e.action='auto_revision' OR {TOUCHED_BY_PERSON}) ORDER BY e.id DESC LIMIT 1)='auto_revision')")

SURGICAL_TARGETS = {
    "script": ("scripting", []),
    "audio": ("tts", ["tts", "subtitles", "render"]),
    "subtitles": ("subtitles", ["subtitles", "render"]),
    "motion": ("animating", ["animate", "render"]),
}


def surgical_auto_revise(c, pid, target_kind, reason_note, max_auto_revisions=2, actor="quality-bot"):
    """Phase 11: Trigger a targeted single-stage self-correction pass, skipping unchanged stages.
    Returns revision detail dict if triggered, or None if cap reached / unsupported target."""
    if target_kind not in SURGICAL_TARGETS:
        return None
    done = c.execute(
        "SELECT count(*) FROM events WHERE entity='production' AND entity_id=%s AND action='auto_revision'",
        (pid,),
    ).fetchone()[0]
    if int(done or 0) >= int(max_auto_revisions):
        return None
    row = c.execute("SELECT status, channel_id FROM productions WHERE id=%s", (pid,)).fetchone()
    if not row:
        return None
    status, channel = row
    restart_status, forced = SURGICAL_TARGETS[target_kind]
    before = snapshot(c, pid, f"auto-revise ({target_kind}): {reason_note}"[:200])
    baseline = {stage: input_hash(c, pid, stage) for stage in INPUTS}
    if target_kind == "script":
        c.execute(
            "INSERT INTO feedback (production_id, channel_id, decision, notes, reviewer, stage) "
            "VALUES (%s,%s,'revise',%s,%s,%s)",
            (pid, channel, f"Auto-revision ({target_kind}): {reason_note}"[:500], actor, status),
        )
    c.execute("UPDATE jobs SET status='failed' WHERE status IN ('dead','queued') AND payload->>'production_id'=%s", (pid,))
    detail = {
        "target": target_kind,
        "restart_status": restart_status,
        "reason": reason_note[:400],
        "attempt": int(done or 0) + 1,
        "from_version": before,
        "baseline": baseline,
        "forced": forced,
    }
    c.execute(
        "INSERT INTO events (actor, entity, entity_id, action, detail) VALUES (%s,'production',%s,'revision',%s)",
        (actor, pid, Jsonb(detail)),
    )
    c.execute(
        "INSERT INTO events (actor, entity, entity_id, action, detail) VALUES (%s,'production',%s,'auto_revision',%s)",
        (actor, pid, Jsonb({"target": target_kind, "attempt": detail["attempt"], "reason": reason_note[:400]})),
    )
    set_status(c, pid, restart_status, {"auto_revision": target_kind, "attempt": detail["attempt"]}, reopen=True)
    return detail
