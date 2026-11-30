"""Conservative, feedback-guided review of a rendered video's text and technical QA."""
import json
import re

from psycopg.types.json import Jsonb

from production import db, latest
import llm
from notifications import notify_bot_decision

MIN_CONFIDENCE = 0.9

INITIAL_GUIDANCE = [
    "P-0001: reject slow openings and weak hooks; opening graphics must follow the spoken words, not sit as a static header.",
    "P-0008: visuals and on-screen headers must match the narration; a good topic does not excuse mismatched visuals.",
    "P-0012: the opening needs a compelling graphic or contextual shot immediately; boring topics should not pass.",
    "P-0009: reject irrelevant stock (for example, a waterfall for Ptolemaic Egypt) and meta narration such as 'you'd learn'.",
    "P-0013: reject clipped text; visuals and text must stay aligned with the speech.",
]


def parse_judgment(text, tags, threshold=MIN_CONFIDENCE):
    """Parse strict JSON. Invalid, low-confidence, or unsupported decisions become abstentions."""
    try:
        match = re.search(r"\{.*\}", text, re.DOTALL)
        if not match:
            raise ValueError("missing JSON")
        result = json.loads(match.group())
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
        if decision == "reject" and (not reasons or any(tags[t].get("positive") for t in reasons)):
            raise ValueError("rejection needs negative reason tags")
        if decision != "abstain" and confidence < threshold:
            decision, reasons = "abstain", []
        if decision == "abstain":
            reasons = []
        return {"decision": decision, "confidence": confidence, "reasons": reasons, "notes": notes}
    except (KeyError, TypeError, ValueError, json.JSONDecodeError):
        return {"decision": "abstain", "confidence": 0.0, "reasons": [], "notes": "The bot could not produce a valid, confident decision."}


def review_messages(training, candidate, tags):
    """Build the model input from owner guidance, prior human decisions, and inspectable evidence."""
    tag_guidance = {k: v.get("guidance") for k, v in tags.items() if v.get("guidance")}
    examples = [{"channel": ch, "decision": decision, "reasons": reasons, "notes": (notes or "")[:240]}
                for ch, decision, reasons, notes in training[:8]]
    system = (
        "You are a conservative video quality reviewer. The evidence contains text, storyboard descriptions, "
        "and technical QA, but no video frames. Do not claim to have seen the pixels or infer what stock footage "
        "actually depicts. If approval or rejection depends on unseen visuals, factual verification, or any "
        "uncertain judgment, abstain for human review. Never approve a failed or missing technical QA. "
        "Use the owner's training examples and reason tags. Return only JSON with keys decision (approve, reject, "
        "or abstain), confidence (0 to 1), reasons (known reason-tag strings), and notes (short evidence-based rationale). "
        "Approve only with confidence >= 0.90 and positive tags; reject only with confidence >= 0.90 and negative tags."
    )
    user = {
        "owner_initial_training": INITIAL_GUIDANCE,
        "recent_human_feedback": examples,
        "reason_tag_guidance": tag_guidance,
        "candidate": candidate,
    }
    return [{"role": "system", "content": system},
            {"role": "user", "content": json.dumps(user, ensure_ascii=False)}]


def review(payload):
    pid = payload["production_id"]
    notification = None
    result = None
    with db() as c:
        setting = c.execute("SELECT value FROM settings WHERE key='review_bot'").fetchone()[0]
        if not setting.get("enabled"):
            return {"production_id": pid, "decision": "disabled"}

        row = c.execute(
            "SELECT p.status, ch.name, t.title, t.score FROM productions p "
            "JOIN channels ch ON ch.id=p.channel_id JOIN topics t ON t.id=p.topic_id WHERE p.id=%s", (pid,)
        ).fetchone()
        if not row:
            raise RuntimeError(f"{pid}: production not found")
        status, channel_name, topic, topic_score = row
        if status != "awaiting_review":
            return {"production_id": pid, "decision": "skipped", "status": status}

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
            "SELECT decision FROM bot_reviews WHERE production_id=%s AND render_sha256=%s", (pid, render_sha)
        ).fetchone()
        if previous:
            return {"production_id": pid, "decision": previous[0], "already_reviewed": True}

        qa = c.execute(
            "SELECT passed, checks FROM qa_reports WHERE production_id=%s ORDER BY id DESC LIMIT 1", (pid,)
        ).fetchone()
        if not qa or not qa[0]:
            judgment = {"decision": "abstain", "confidence": 1.0, "reasons": [],
                        "notes": "Technical video QA is missing or failed; leaving this for a human."}
            model = "technical-gate"
        else:
            script = latest(c, pid, "script")[0].read_text()
            board = json.loads(latest(c, pid, "storyboard")[0].read_text())
            facts = json.loads(latest(c, pid, "factsheet")[0].read_text())
            _, subtitle_qa = latest(c, pid, "srt")
            scene_assets = c.execute(
                "SELECT kind, meta FROM artifacts WHERE production_id=%s AND kind LIKE 'scene%%_video' ORDER BY kind", (pid,)
            ).fetchall()
            candidate = {
                "production_id": pid, "channel": channel_name, "topic": topic, "topic_score": float(topic_score),
                "script": script[:5000], "verified_facts": facts.get("facts", [])[:25],
                "source_url": facts.get("source_url"),
                "scenes": [{"scene": s.get("scene"), "narration": s.get("narration"),
                            "asset_query": s.get("asset_query"), "on_screen_text": s.get("on_screen_text")}
                           for s in board.get("scenes", [])[:12]],
                "technical_qa": qa[1], "subtitle_qa": subtitle_qa,
                "stock_asset_queries": [{"scene": k, "query": m.get("query")} for k, m in scene_assets],
            }
            training = c.execute(
                "SELECT channel_id, decision, reasons, notes FROM feedback WHERE reviewer <> 'quality-bot' "
                "ORDER BY created_at DESC LIMIT 12"
            ).fetchall()
            tags = c.execute("SELECT value->'tags' FROM settings WHERE key='feedback'").fetchone()[0]
            config = c.execute("SELECT value->'writer' FROM settings WHERE key='llm'").fetchone()[0]
            c.commit()
            response, _ = llm.complete(
                c, "writer", review_messages(training, candidate, tags), max_tokens=300,
                production_id=pid, task="quality_review", temperature=0.1,
            )
            judgment = parse_judgment(response, tags)
            model = config["model"]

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
            "INSERT INTO bot_reviews (production_id, render_sha256, decision, confidence, reasons, notes, model) "
            "VALUES (%s,%s,%s,%s,%s,%s,%s) ON CONFLICT (production_id, render_sha256) DO NOTHING RETURNING id",
            (pid, render_sha, judgment["decision"], judgment["confidence"], judgment["reasons"], judgment["notes"], model),
        ).fetchone()
        if not inserted:
            return {"production_id": pid, "decision": "already_reviewed"}

        if judgment["decision"] == "approve":
            c.execute(
                "INSERT INTO approvals (production_id, decision, reviewer, render_sha256, metadata_sha256, notes) "
                "VALUES (%s,'approve','quality-bot',%s,%s,%s)",
                (pid, render_sha, metadata_sha, judgment["notes"]),
            )
            c.execute("UPDATE productions SET status='approved', updated_at=now() WHERE id=%s AND status='awaiting_review'", (pid,))
        elif judgment["decision"] == "reject":
            c.execute("UPDATE productions SET status='rejected', updated_at=now() WHERE id=%s AND status='awaiting_review'", (pid,))
            if {"boring_topic", "wrong_niche"} & set(judgment["reasons"]):
                c.execute("UPDATE topics SET status='rejected' WHERE id=(SELECT topic_id FROM productions WHERE id=%s)", (pid,))
        c.execute(
            "INSERT INTO events (actor, entity, entity_id, action, detail) VALUES "
            "('quality-bot','production',%s,%s,%s)",
            (pid, f"bot_review_{judgment['decision']}", Jsonb({
                "confidence": judgment["confidence"], "reasons": judgment["reasons"], "notes": judgment["notes"],
            })),
        )
        result = {"production_id": pid, **judgment}
        if judgment["decision"] in ("approve", "reject"):
            notification = (pid, channel_name, topic, judgment)
    if notification:
        notify_bot_decision(*notification)
    return result
