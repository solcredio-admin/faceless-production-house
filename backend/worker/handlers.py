"""Job handlers. Each takes the job payload (dict) and returns a JSON-able dict, or raises.

Phase 2 ships only test kinds; research/llm/tts/asr/render/qa handlers arrive in Phases 3–5.
"""
import time


def noop(payload):
    return {"echo": payload}


def sleep(payload):
    """For testing timeouts and restart recovery."""
    time.sleep(float(payload.get("seconds", 5)))
    return {"slept": payload.get("seconds", 5)}


def fail(payload):
    """For testing retries and the dead-letter queue."""
    raise RuntimeError(payload.get("message", "requested failure"))


def research(payload):
    import research as r  # imported lazily: only the research runner needs it
    return r.run(payload)


def topic_qa(payload):
    import topic_qa as q
    return q.run(payload)


def _lazy(module, fn):
    def run(payload):
        return getattr(__import__(module), fn)(payload)
    return run


REGISTRY = {"noop": noop, "sleep": sleep, "fail": fail, "research": research, "topic_qa": topic_qa,
            "start_production": _lazy("production", "start_production"), "script": _lazy("production", "script"),
            "storyboard": _lazy("production", "storyboard"), "tts": _lazy("speech", "tts"), "subtitles": _lazy("speech", "subtitles"),
            "assets": _lazy("render", "assets"), "render": _lazy("render", "render"),
            "video_qa": _lazy("render", "video_qa"), "metadata": _lazy("render", "metadata"),
            "playback_check": _lazy("render", "playback_check"), "animate": _lazy("animate", "animate"),
            "bot_review": _lazy("review_bot", "review"),
            "schedule": _lazy("publishing", "schedule"), "publish": _lazy("publishing", "publish"), "verify": _lazy("publishing", "verify"),
            "analytics": _lazy("analytics", "collect"), "portfolio": _lazy("analytics", "portfolio"),
            "watchdog": _lazy("ops", "watchdog"), "report": _lazy("ops", "report")}
