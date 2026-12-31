"""Conservative, feedback-guided review of a rendered video's text and technical QA."""
import json
import re

from psycopg.types.json import Jsonb

from production import db, explicit, latest, set_status
import llm
import multimodal_qa
import revise
from notifications import notify_bot_decision

MIN_CONFIDENCE = 0.98
UNVERIFIABLE_APPROVAL_TAGS = {"good_visuals", "good_voice"}
REQUIRED_TECHNICAL_CHECKS = {
    "resolution", "aspect_9_16", "fps", "duration", "audio_present", "loudness",
    "true_peak", "no_black_frames", "no_frozen_frames", "size", "subtitles",
}
REQUIRED_SUBTITLE_CHECKS = {"sync_ok", "within_audio", "reading_speed_ok", "line_length_ok"}

INITIAL_GUIDANCE = [
    "P-0001: reject slow openings and weak hooks; opening graphics must follow the spoken words, not sit as a static header.",
    "P-0008: visuals and on-screen headers must match the narration; a good topic does not excuse mismatched visuals.",
    "P-0012: the opening needs a compelling graphic or contextual shot immediately; boring topics should not pass.",
    "P-0009: reject irrelevant stock (for example, a waterfall for Ptolemaic Egypt) and meta narration such as 'you'd learn'.",
    "P-0013: reject clipped text; visuals and text must stay aligned with the speech.",
]


def reply_schema(tags):
    """Constrains the model so its answer is always readable: a verdict can only carry reasons of its own kind.
    Free choice let it say reject with praise tags, which parse_judgment throws out as unreadable."""
    def verdict(decision, positive):
        names = sorted(t for t in tags if bool(tags[t].get("positive")) == positive)
        return {"type": "object", "additionalProperties": False, "required": ["decision", "confidence", "reasons", "notes"],
                "properties": {"decision": {"type": "string", "enum": [decision]}, "confidence": {"type": "number"},
                               "reasons": {"type": "array", "items": {"type": "string", "enum": names}, "minItems": 1, "maxItems": 4},
                               "notes": {"type": "string", "minLength": 20, "maxLength": 600}}}

    # wrapped: Agy and Claude only accept an object at the root of a schema
    return {"type": "object", "additionalProperties": False, "required": ["verdict"],
            "properties": {"verdict": {"anyOf": [verdict("approve", True), verdict("reject", False)]}}}


def parse_judgment(text, tags, threshold=MIN_CONFIDENCE):
    """Parse strict JSON. An unsure approval abstains; an unreadable answer is marked unanswered."""
    try:
        match = re.search(r"\{.*\}", text, re.DOTALL)
        if not match:
            raise ValueError("missing JSON")
        result = json.loads(match.group())
        result = result.get("verdict", result)
        decision = result["decision"]
        if isinstance(result["confidence"], bool) or not isinstance(result["confidence"], (int, float)):
            raise ValueError("invalid confidence")
        confidence = float(result["confidence"])
        reasons = result["reasons"]
        if not isinstance(result["notes"], str):
            raise ValueError("invalid rationale")
        notes = result["notes"].strip()[:2000]
        if decision not in ("approve", "reject", "abstain") or not 0 <= confidence <= 1:
            raise ValueError("invalid decision or confidence")
        if not isinstance(reasons, list) or not all(isinstance(t, str) and t in tags for t in reasons):
            raise ValueError("invalid reason tags")
        if not notes:
            raise ValueError("missing rationale")
        if decision == "approve" and (not reasons or any(not tags[t].get("positive") for t in reasons)):
            raise ValueError("approval needs positive reason tags")
        if decision == "approve" and UNVERIFIABLE_APPROVAL_TAGS.intersection(reasons):
            return {"decision": "abstain", "confidence": confidence, "reasons": [],
                    "notes": "The bot cannot inspect rendered footage or hear narration, so visual or voice quality cannot support approval."}
        if decision == "reject":
            reasons = [t for t in reasons if not tags[t].get("positive")]
            if not reasons:
                raise ValueError("rejection needs negative reason tags")
        if decision == "approve" and confidence < threshold:
            decision, notes = "abstain", f"Only {confidence:.0%} sure it should be approved (the bar is {threshold:.0%}). {notes}"
        if decision == "abstain":
            reasons = []
        return {"decision": decision, "confidence": confidence, "reasons": reasons, "notes": notes}
    except (KeyError, TypeError, ValueError, json.JSONDecodeError):
        return {"decision": "abstain", "confidence": 0.0, "reasons": [], "unanswered": True,
                "notes": "The bot could not produce a readable decision, so this video is left for you."}


def approval_gate(qa_passed, technical_qa, subtitle_qa):
    """Fail closed if a critical machine-checked video or subtitle check is absent or false."""
    if qa_passed is not True:
        return "Technical video QA is missing or failed."
    checks = technical_qa.get("checks") if isinstance(technical_qa, dict) else None
    if isinstance(checks, dict) and "aspect_16_9" in checks:  # an episode is checked for its own shape
        checks = {**checks, "aspect_9_16": checks["aspect_16_9"]}
    if not isinstance(checks, dict) or not REQUIRED_TECHNICAL_CHECKS.issubset(checks):
        return "Technical QA is missing required checks."
    if failed := [n for n in sorted(REQUIRED_TECHNICAL_CHECKS) if checks[n] is not True]:
        return f"Technical video QA did not pass: {', '.join(n.replace('_', ' ') for n in failed)}."
    if not isinstance(subtitle_qa, dict) or not REQUIRED_SUBTITLE_CHECKS.issubset(subtitle_qa):
        return "Subtitle QA is missing required readability or sync checks."
    if failed := [n for n in sorted(REQUIRED_SUBTITLE_CHECKS) if subtitle_qa[n] is not True]:
        return f"Subtitle check did not pass: {', '.join(n.removesuffix('_ok').replace('_', ' ') for n in failed)}."
    return None


def select_training(rows, approval_limit=2, correction_limit=6):
    """Keep scarce owner approvals as standards while emphasizing recent corrections."""
    selected, approvals, corrections = [], 0, 0
    for row in rows:
        if row[1] == "approve":
            if approvals >= approval_limit:
                continue
            approvals += 1
        else:
            if corrections >= correction_limit:
                continue
            corrections += 1
        selected.append(row)
    return selected


def automated_outcome(judgment):
    """Unsure candidates fail the strict publish bar. A video the bot never judged is left for the owner."""
    if judgment["decision"] != "abstain" or judgment.get("unanswered"):
        return judgment
    return {
        "decision": "reject",
        "confidence": judgment["confidence"],
        "reasons": ["other"],
        "notes": f"Rejected because the strict publish bar was not met. {judgment['notes']}",
    }


def review_messages(training, candidate, tags):
    """Build the model input from owner guidance, prior human decisions, and inspectable evidence."""
    tag_guidance = {k: v.get("guidance") for k, v in tags.items() if v.get("guidance")}
    examples = [{"channel": ch, "decision": decision, "reasons": reasons, "notes": (notes or "")[:240]}
                for ch, decision, reasons, notes in select_training(training)]
    system = (
        "You are an exceptionally strict video quality reviewer. Default to reject, not approve; approval is rare. "
        "Approve only when the evidence clearly shows an excellent, publish-ready video: an immediately compelling "
        "specific hook, accurate and specific narration supported by the supplied facts, a coherent story with no "
        "filler or meta narration, a memorable ending, and every technical and subtitle check passing. A merely "
        "acceptable script or a high topic score is not enough. Reject whenever you cannot approve, and always say "
        "exactly why. Evidence includes text, storyboard descriptions, source facts, and technical "
        "and subtitle QA, but no video frames or audio. Owner examples include scarce approvals plus recent "
        "corrections, so treat approval examples as a high bar and corrections as explicit disqualifiers. "
        "Do not claim to have seen the pixels "
        "or heard the narration. If approval depends on unseen visuals, voice quality, factual "
        "verification beyond the supplied facts, or any uncertain judgment, do not approve. Never use "
        "good_visuals or good_voice as approval evidence. Never approve incomplete, failed, or missing technical "
        "or subtitle QA. "
        "Use the owner's training examples and reason tags. Return only JSON with keys decision (approve or reject), "
        "confidence (0 to 1), reasons (1 to 4 known reason-tag strings: positive tags to approve, problem tags to reject), "
        "and notes (at most three sentences naming the concrete problem or strength, quoting the line it is about). "
        "Approve only with confidence >= 0.98 and positive tags."
    )
    user = {
        "owner_initial_training": INITIAL_GUIDANCE,
        "recent_human_feedback": examples,
        "reason_tag_guidance": tag_guidance,
        "candidate": candidate,
    }
    return [{"role": "system", "content": system},
            {"role": "user", "content": json.dumps(user, ensure_ascii=False)}]


SURE = 0.8   # after one rewrite only a rejection this sure stops a script: a reviewer always finds something, and nothing would ever be drawn
SCRIPT_REVIEW = (
    "You review scripts for short educational videos before they are drawn. Drawing takes hours, so a weak script must stop here, and a "
    "good one must not be held up. Judge only what the script says; the picture, voice and captions are checked later. Reject for a concrete "
    "defect a viewer would notice: an opening line without a specific, surprising detail; a claim the supplied facts do not support or "
    "contradict; filler or meta narration about the video itself; a story that does not follow; repetition; an ending without a takeaway. "
    "Do not reject for taste, for something that could merely be better, or for facts you cannot check beyond the sheet if the sheet supports "
    "them. Treat the owner's corrections as disqualifiers. Return only JSON with decision (approve or reject), confidence (0 to 1), reasons "
    "(1 to 4 reason tags: positive ones to approve, problem ones to reject) and notes (at most three sentences; for a rejection, quote the "
    "line and say how to fix it)."
)


def script_verdict(c, pid):
    """The stored review of exactly this script, or None."""
    row = c.execute("SELECT detail FROM events WHERE entity='production' AND entity_id=%s AND action='script_review' AND detail->>'script_sha256'="
                    "(SELECT sha256 FROM artifacts WHERE production_id=%s AND kind='script' ORDER BY version DESC LIMIT 1) ORDER BY id DESC LIMIT 1", (pid, pid)).fetchone()
    return row[0] if row else None


def before_drawing(pid):
    """Reviews an automatic video's script before Blender spends hours on it. None: draw it. Else the script goes back to be
    rewritten (or the video is rejected once its repairs are used up) and the result of that is returned."""
    with db() as c:
        row = c.execute("SELECT p.source, ch.name, t.title, p.status FROM productions p JOIN channels ch ON ch.id=p.channel_id "
                        "JOIN topics t ON t.id=p.topic_id WHERE p.id=%s", (pid,)).fetchone()
        setting = c.execute("SELECT value FROM settings WHERE key='review_bot'").fetchone()[0]
        if row[0] != "auto" or not setting.get("enabled"):
            return None
        judgment = script_verdict(c, pid)
        if not judgment:
            path, _ = latest(c, pid, "script")
            script = path.read_text()
            if unsafe := explicit(script):
                judgment = {"decision": "reject", "confidence": 1.0, "reasons": ["other"], "notes": f"Explicit wording: {', '.join(unsafe[:5])}."}
            else:
                facts = json.loads(latest(c, pid, "factsheet")[0].read_text())
                tags = c.execute("SELECT value->'tags' FROM settings WHERE key='feedback'").fetchone()[0]
                tags = {t: v for t, v in tags.items() if t not in UNVERIFIABLE_APPROVAL_TAGS}   # nothing to see or hear yet
                training = c.execute("SELECT channel_id, decision, reasons, notes FROM feedback WHERE reviewer <> 'quality-bot' "
                                     "AND template IS DISTINCT FROM 'curated' ORDER BY created_at DESC LIMIT 500").fetchall()
                messages = review_messages(training, {"channel": row[1], "topic": row[2], "script": script[:10000], "verified_facts": facts.get("facts", [])[:45]}, tags)
                messages[0]["content"] = SCRIPT_REVIEW
                c.commit()
                reply, _ = llm.complete(c, "writer", messages, max_tokens=700, production_id=pid, task="quality_review", temperature=0.1, schema=reply_schema(tags))
                judgment = parse_judgment(reply, tags, threshold=0)
                if judgment.get("unanswered"):
                    c.commit()  # keep the ai_usage row
                    raise RuntimeError("the script review came back unreadable")
                again = c.execute("SELECT 1 FROM events WHERE entity='production' AND entity_id=%s AND action='script_review' LIMIT 1", (pid,)).fetchone()
                if judgment["decision"] == "reject" and again and judgment["confidence"] < SURE:
                    judgment = {**judgment, "decision": "approve", "reasons": [], "notes": f"Good enough to draw. Small remark: {judgment['notes']}"}
            sha = c.execute("SELECT sha256 FROM artifacts WHERE production_id=%s AND kind='script' ORDER BY version DESC LIMIT 1", (pid,)).fetchone()[0]
            c.execute("INSERT INTO events (actor, entity, entity_id, action, detail) VALUES ('quality-bot','production',%s,'script_review',%s)",
                      (pid, Jsonb({**judgment, "script_sha256": sha})))
        if judgment["decision"] != "reject":
            return None
        cfg = c.execute("SELECT value FROM settings WHERE key='autonomy'").fetchone()
        revised = revise.surgical_auto_revise(c, pid, "script", judgment["notes"], max_auto_revisions=int((cfg[0] if cfg else {}).get("max_auto_revisions", 2)))
        if not revised:
            set_status(c, pid, "rejected", {"why": "script review", "notes": judgment["notes"]})
        return {"production_id": pid, "script_review": judgment["notes"], "sent_to": revised["target"] if revised else "rejected"}


def approve(c, pid, render_sha, metadata_sha, notes):
    c.execute(
        "INSERT INTO approvals (production_id, decision, reviewer, render_sha256, metadata_sha256, notes) "
        "VALUES (%s,'approve','quality-bot',%s,%s,%s)",
        (pid, render_sha, metadata_sha, notes),
    )
    c.execute("UPDATE productions SET status='approved', updated_at=now() WHERE id=%s AND status='awaiting_review'", (pid,))


def release_held(c, channel_id, tier, actor):
    """Approve what the bot passed while the circuit-breaker held it. Spot checks, supervised channels, files changed
    since the bot looked and videos a person has acted on since all stay with the owner. Tier 3 has no spot checks,
    so it also releases those left from tier 2."""
    if tier == 1:
        return []
    row = c.execute("SELECT value FROM settings WHERE key='autonomy'").fetchone()
    pct = int((row[0] if row else {}).get("spot_check_sample_pct", 10))
    held = c.execute(
        "SELECT p.id, r.sha256, m.sha256, br.notes FROM productions p "
        "JOIN LATERAL (SELECT sha256 FROM artifacts WHERE production_id=p.id AND kind='render' ORDER BY version DESC LIMIT 1) r ON true "
        "JOIN LATERAL (SELECT sha256, created_at FROM artifacts WHERE production_id=p.id AND kind='metadata' ORDER BY version DESC LIMIT 1) m ON true "
        "JOIN bot_reviews br ON br.production_id=p.id AND br.render_sha256=r.sha256 AND br.decision='approve' AND m.created_at <= br.created_at "
        "JOIN LATERAL (SELECT id, detail FROM events WHERE entity='production' AND entity_id=p.id AND action LIKE 'bot\\_review\\_%%' "
        "ORDER BY id DESC LIMIT 1) b ON b.detail->>'held_for_human' = ANY(%s) "
        "WHERE p.channel_id=%s AND p.status='awaiting_review' AND NOT EXISTS (SELECT 1 FROM events e WHERE e.entity='production' "
        f"AND e.entity_id=p.id AND e.id > b.id AND ({revise.TOUCHED_BY_PERSON})) ORDER BY p.id FOR UPDATE OF p",
        (["circuit_breaker_tripped"] + ["tier_2_spot_check"] * (tier == 3), channel_id)).fetchall()
    released = []
    for pid, render_sha, metadata_sha, notes in held:
        if tier == 2 and multimodal_qa.should_spot_check(pid, pct):
            continue
        approve(c, pid, render_sha, metadata_sha, notes)
        c.execute("INSERT INTO events (actor, entity, entity_id, action, detail) VALUES (%s,'production',%s,'approved',%s)",
                  (actor, pid, Jsonb({"released_by": "circuit_breaker_reset"})))
        released.append(pid)
    return released


def review(payload):
    pid = payload["production_id"]
    notification = None
    result = None
    with db() as c:
        setting = c.execute("SELECT value FROM settings WHERE key='review_bot'").fetchone()[0]
        if not setting.get("enabled"):
            return {"production_id": pid, "decision": "disabled"}

        row = c.execute(
            "SELECT p.status, p.channel_id, ch.name, t.title, t.score, "
            "p.updated_at <= now() - interval '5 minutes', "
            "coalesce(ch.autonomy_tier, 2), coalesce(ch.circuit_breaker, '{}'::jsonb), p.template, p.format "
            "FROM productions p "
            "JOIN channels ch ON ch.id=p.channel_id JOIN topics t ON t.id=p.topic_id WHERE p.id=%s", (pid,)
        ).fetchone()
        if not row:
            raise RuntimeError(f"{pid}: production not found")
        status, channel_id, channel_name, topic, topic_score, review_due = row[:6]
        autonomy_tier = row[6] if len(row) > 6 else 2
        circuit_breaker = row[7] if len(row) > 7 else {}
        template = row[8] if len(row) > 8 else None
        fmt = row[9] if len(row) > 9 else "short-9x16"
        if status != "awaiting_review":
            return {"production_id": pid, "decision": "skipped", "status": status}
        if not review_due:
            return {"production_id": pid, "decision": "waiting", "reason": "human review window"}
        autonomy_cfg_row = c.execute("SELECT value FROM settings WHERE key='autonomy'").fetchone()
        autonomy_cfg = autonomy_cfg_row[0] if autonomy_cfg_row else {}

        render_sha = c.execute(
            "SELECT sha256 FROM artifacts WHERE production_id=%s AND kind='render' ORDER BY version DESC LIMIT 1", (pid,)
        ).fetchone()
        metadata_sha = c.execute(
            "SELECT sha256 FROM artifacts WHERE production_id=%s AND kind='metadata' ORDER BY version DESC LIMIT 1", (pid,)
        ).fetchone()
        if not render_sha or not metadata_sha:
            raise RuntimeError(f"{pid}: render or metadata is missing")
        render_sha, metadata_sha = render_sha[0], metadata_sha[0]
        previous = c.execute(
            "SELECT decision, notes FROM bot_reviews WHERE production_id=%s AND render_sha256=%s", (pid, render_sha)
        ).fetchone()
        if previous and c.execute(f"SELECT 1 FROM productions p WHERE p.id=%s AND p.status='awaiting_review' AND {revise.REPAIR_CHANGED_NOTHING} "
                                  "FOR UPDATE OF p", (pid,)).fetchone():
            set_status(c, pid, "rejected", {"why": "the repair changed nothing", "notes": previous[1]})
            return {"production_id": pid, "decision": "reject", "reason": "the repair changed nothing"}
        if previous:
            return {"production_id": pid, "decision": previous[0], "already_reviewed": True}

        qa = c.execute(
            "SELECT passed, checks FROM qa_reports WHERE production_id=%s ORDER BY id DESC LIMIT 1", (pid,)
        ).fetchone()
        subtitle_row = c.execute(
            "SELECT meta FROM artifacts WHERE production_id=%s AND kind='srt' ORDER BY version DESC LIMIT 1", (pid,)
        ).fetchone()
        subtitle_qa = subtitle_row[0] if subtitle_row else {}
        blocker = approval_gate(qa[0] if qa else False, qa[1] if qa else {}, subtitle_qa)
        mm_report = multimodal_qa.inspect_production(c, pid) if autonomy_cfg.get("vision_enabled", True) else {"inspected": False}
        # everything a viewer hears or reads: the script, then the title, description and tags
        unsafe = explicit(" ".join(latest(c, pid, kind)[0].read_text() for kind in ("script", "metadata")))
        if unsafe:
            judgment = {"decision": "reject", "confidence": 1.0, "reasons": ["other"], "notes": f"Explicit wording: {', '.join(unsafe[:5])}."}
            model = "safety-gate"
        elif blocker:
            judgment = {"decision": "reject", "confidence": 1.0, "reasons": ["subtitles" if blocker.startswith("Subtitle") else "other"],
                        "notes": blocker}
            model = "technical-gate"
        elif mm_report.get("inspected") and not mm_report.get("ok"):
            mm_issues = (
                (mm_report.get("visual", {}).get("issues") or [])
                + (mm_report.get("audio", {}).get("issues") or [])
                + (mm_report.get("vision", {}).get("issues") or [])
            )
            mm_reason = "bad_voice" if (mm_report.get("audio", {}).get("issues") or []) else "bad_visuals"
            judgment = {
                "decision": "reject",
                "confidence": 1.0,
                "reasons": [mm_reason],
                "notes": "Multimodal QA flagged: " + "; ".join(mm_issues[:3]),
            }
            model = "multimodal-gate"
        elif (seen := script_verdict(c, pid)) and seen["decision"] == "approve":  # reviewed before it was drawn, and unchanged since
            judgment = {k: seen[k] for k in ("decision", "confidence", "reasons", "notes")}
            model = "script-review"
        else:
            script = latest(c, pid, "script")[0].read_text()
            board = json.loads(latest(c, pid, "storyboard")[0].read_text())
            facts = json.loads(latest(c, pid, "factsheet")[0].read_text())
            is_long = fmt == "long-16x9"
            candidate = {
                "production_id": pid, "channel": channel_name, "format": fmt, "topic": topic, "topic_score": float(topic_score),
                "script": script[:10000 if is_long else 5000], "verified_facts": facts.get("facts", [])[:45 if is_long else 25],
                "source_url": facts.get("source_url"),
                "scenes": [{"scene": s.get("scene"), "narration": s.get("narration"),
                            "on_screen_text": s.get("on_screen_text")}
                           for s in board.get("scenes", [])[:12]],
                "technical_qa": qa[1], "subtitle_qa": subtitle_qa,
                "multimodal_qa": mm_report,
            }
            training = c.execute(
                "SELECT channel_id, decision, reasons, notes FROM feedback WHERE reviewer <> 'quality-bot' AND template IS DISTINCT FROM 'curated' "
                "ORDER BY created_at DESC LIMIT 500"
            ).fetchall()
            tags = c.execute("SELECT value->'tags' FROM settings WHERE key='feedback'").fetchone()[0]
            c.commit()
            response, used = llm.complete(
                c, "writer", review_messages(training, candidate, tags), max_tokens=700,
                production_id=pid, task="quality_review", temperature=0.1, schema=reply_schema(tags),
            )
            judgment = parse_judgment(response, tags)
            model = used.get("model") or "unknown"

        judgment = automated_outcome(judgment)

        # A human may decide while the model is working; never overwrite that decision.
        status_row = c.execute("SELECT status FROM productions WHERE id=%s FOR UPDATE", (pid,)).fetchone()
        setting = c.execute("SELECT value FROM settings WHERE key='review_bot'").fetchone()[0]
        status_now = status_row[0] if status_row else None
        if not setting.get("enabled") or status_now != "awaiting_review":
            return {"production_id": pid, "decision": "skipped", "status": status_now}
        current_hashes = dict(c.execute(
            "SELECT DISTINCT ON (kind) kind, sha256 FROM artifacts WHERE production_id=%s AND kind IN ('render','metadata') "
            "ORDER BY kind, version DESC", (pid,)
        ).fetchall())
        if current_hashes.get("render") != render_sha or current_hashes.get("metadata") != metadata_sha:
            return {"production_id": pid, "decision": "skipped", "reason": "render or metadata changed during review"}

        inserted = c.execute(
            "INSERT INTO bot_reviews (production_id, render_sha256, decision, confidence, reasons, notes, model, multimodal_qa) "
            "VALUES (%s,%s,%s,%s,%s,%s,%s,%s) ON CONFLICT (production_id, render_sha256) DO NOTHING RETURNING id",
            (pid, render_sha, judgment["decision"], judgment["confidence"], judgment["reasons"], judgment["notes"], model, Jsonb(mm_report)),
        ).fetchone()
        if not inserted:
            return {"production_id": pid, "decision": "already_reviewed"}

        cb_tripped = bool((circuit_breaker or {}).get("tripped"))
        auto_revised = None
        held_for_human = None

        if judgment["decision"] == "approve":
            if cb_tripped:
                held_for_human = "circuit_breaker_tripped"
            elif int(autonomy_tier) == 1:
                held_for_human = "tier_1_supervised"
            elif int(autonomy_tier) == 2 and multimodal_qa.should_spot_check(pid, int(autonomy_cfg.get("spot_check_sample_pct", 10))):
                held_for_human = "tier_2_spot_check"
            else:
                approve(c, pid, render_sha, metadata_sha, judgment["notes"])
        elif judgment["decision"] == "reject":
            # Phase 11: Attempt surgical self-correction before blunt rejection (capped per video).
            target_kind, _ = (None, None) if model == "safety-gate" else multimodal_qa.diagnose_surgical_target(judgment["reasons"], judgment["notes"], mm_report)
            if target_kind:
                auto_revised = revise.surgical_auto_revise(
                    c, pid, target_kind, judgment["notes"],
                    max_auto_revisions=int(autonomy_cfg.get("max_auto_revisions", 2)),
                )
            if not auto_revised:
                # only a sure verdict from the model may retire a topic or tighten a channel's script checks
                sure = judgment["reasons"] if model not in ("safety-gate", "technical-gate", "multimodal-gate") and judgment["confidence"] >= MIN_CONFIDENCE else []
                c.execute("UPDATE productions SET status='rejected', updated_at=now() WHERE id=%s AND status='awaiting_review'", (pid,))
                if {"boring_topic", "wrong_niche"} & set(sure):
                    c.execute("UPDATE topics SET status='rejected' WHERE id=(SELECT topic_id FROM productions WHERE id=%s)", (pid,))
                import learning
                learning.calibrate(c, channel_id, () if template in learning.NOT_A_SHORT else sure, relax_on_failures=False)
        c.execute(
            "INSERT INTO events (actor, entity, entity_id, action, detail) VALUES "
            "('quality-bot','production',%s,%s,%s)",
            (pid, f"bot_review_{judgment['decision']}", Jsonb({
                "confidence": judgment["confidence"], "reasons": judgment["reasons"], "notes": judgment["notes"],
                "autonomy_tier": int(autonomy_tier), "held_for_human": held_for_human,
                "auto_revised": auto_revised["target"] if auto_revised else None,
            })),
        )
        result = {
            "production_id": pid, **judgment,
            "held_for_human": held_for_human,
            "auto_revised": auto_revised["target"] if auto_revised else None,
        }
        if judgment["decision"] in ("approve", "reject") and not held_for_human:
            notification = (pid, channel_name, topic, judgment)
    if notification:
        notify_bot_decision(*notification)
    return result
