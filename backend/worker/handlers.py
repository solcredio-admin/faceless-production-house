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


REGISTRY = {"noop": noop, "sleep": sleep, "fail": fail, "research": research, "topic_qa": topic_qa}
