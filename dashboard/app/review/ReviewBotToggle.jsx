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
        When on, it waits five minutes after a video enters the review queue, giving you time to watch it. Then it reviews
        using your past feedback, script/storyboard and technical QA.
        High-confidence passes are approved and queued for upload at the next channel slot when a publishing account
        is enabled, filling up to five different times per day as approvals arrive; rejects are recorded.
        Confident bot decisions tune future hook/template choices and rejection tags tighten script QA.
        Uncertain decisions fail closed as rejects so the queue keeps moving. Turn it off to keep new videos in the queue for manual review;
        rejected bot decisions can also be reopened from their detail page.
        It cannot inspect video frames or hear narration, so it will not approve based on unverified visual/audio quality.
        Bot-approved YouTube uploads are public by default; an explicit account privacy setting takes precedence.
      </p>
      {error && <p className="error" role="alert">{error}</p>}
    </section>
  );
}
