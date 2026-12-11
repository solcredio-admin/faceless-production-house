"use client";
import { useState } from "react";

export default function ReviewBotToggle({ initialEnabled }) {
  const [enabled, setEnabled] = useState(initialEnabled);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);

  async function toggle() {
    const next = !enabled;
    setBusy(true);
    setError(null);
    try {
      const res = await fetch("/api/review-bot", {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ enabled: next }),
      });
      const body = await res.json();
      if (!res.ok) throw new Error(body.error || "Couldn't update the review bot.");
      setEnabled(body.enabled);
    } catch (e) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="panel review-bot">
      <label>
        <input type="checkbox" checked={enabled} disabled={busy} onChange={toggle} />
        <strong>Enable automatic quality decisions</strong>
        <span>{busy ? "Saving…" : enabled ? "On" : "Off"}</span>
      </label>
      <p className="note">
        Five minutes after a video reaches the queue, the bot reviews it against your past feedback and QA. Confident approvals are queued for the next
        channel slot; uncertain ones are rejected so the queue keeps moving, and you can reopen any of them. It cannot see frames or hear narration,
        so it never approves on visual or audio quality alone. Turn it off to review everything yourself.
      </p>
      {error && <p className="error" role="alert">{error}</p>}
    </section>
  );
}
