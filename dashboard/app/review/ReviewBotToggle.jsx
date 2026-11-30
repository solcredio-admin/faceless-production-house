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
        Uses your past review feedback, the script/storyboard and technical QA. It cannot inspect video frames;
        uncertain or visual-only judgments stay in the human queue. Bot approvals enter the existing schedule
        (YouTube remains private by default).
      </p>
      {error && <p className="error" role="alert">{error}</p>}
    </section>
  );
}
