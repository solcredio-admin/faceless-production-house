"""Telegram notifications for worker decisions and publishing events."""
import json
import logging
import os
import urllib.request

log = logging.getLogger("fphouse")


def telegram(text):
    """Send an outbound Telegram message without letting notification failures affect the job."""
    token, chat = os.environ.get("TELEGRAM_BOT_TOKEN"), os.environ.get("TELEGRAM_CHAT_ID")
    if not (token and chat):
        return False
    try:
        request = urllib.request.Request(
            f"https://api.telegram.org/bot{token}/sendMessage",
            json.dumps({"chat_id": chat, "text": text}).encode(),
            {"Content-Type": "application/json"},
        )
        with urllib.request.urlopen(request, timeout=10) as response:
            response.read()
        return True
    except Exception as e:
        log.warning("telegram failed: %s", type(e).__name__)
        return False


def notify_bot_decision(production_id, channel, topic, judgment):
    decision = judgment["decision"]
    if decision not in ("approve", "reject"):
        return False
    text = (
        f"FPHouse quality bot {decision.upper()}\n"
        f"Production: {production_id}\n"
        f"Channel: {channel}\n"
        f"Topic: {topic}\n"
        f"Confidence: {judgment['confidence']:.0%}\n"
        f"Reasons: {', '.join(judgment.get('reasons', [])).replace('_', ' ')}\n"
        f"Notes: {judgment['notes'][:1200]}"
    )
    return telegram(text)


def notify_review_decision(production_id, channel, topic, decision, reviewer, reasons=(), notes=None):
    if decision not in ("approve", "reject"):
        return False
    details = []
    if reasons:
        details.append(f"Reasons: {', '.join(reasons)}")
    if notes:
        details.append(f"Notes: {notes[:1200]}")
    detail_text = "\n\n" + "\n".join(details) if details else ""
    text = (
        f"FPHouse video {decision.upper()} by {reviewer}\n"
        f"Production: {production_id}\n"
        f"Channel: {channel}\n"
        f"Topic: {topic}{detail_text}"
    )
    return telegram(text)


def notify_video_uploaded(production_id, channel, platform, account, title, url):
    text = (
        f"FPHouse video uploaded\n"
        f"Production: {production_id}\n"
        f"Channel: {channel}\n"
        f"Destination: {platform} / {account or platform}\n"
        f"Title: {title or '(untitled)'}\n"
        f"URL: {url or '(not provided)'}"
    )
    return telegram(text)
