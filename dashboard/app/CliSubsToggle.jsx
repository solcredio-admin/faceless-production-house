"use client";
import { useEffect, useState } from "react";

// Global kill switch: production runs on the Agy subscription first, then Claude. Off pauses it; no local model takes over.
export default function CliSubsToggle() {
  const [state, setState] = useState(null);
  const [failed, setFailed] = useState(false);

  async function call(options) {
    try {
      const res = await fetch("/api/cli-subs", { cache: "no-store", ...options });
      if (!res.ok) throw new Error();
      const next = await res.json();
      setState(next);
      window.dispatchEvent(new CustomEvent("cli-subs", { detail: !!next.enabled }));   // the usage panel shows the pause at once
      setFailed(false);
    } catch {
      setFailed(true);
    }
  }

  useEffect(() => {
    call();
    const timer = setInterval(() => call(), 20000);
    return () => clearInterval(timer);
  }, []);

  const note = !state ? "checking" : failed ? "not saved" : state.enabled ? "on" : "off";
  return (
    <button
      type="button"
      role="switch"
      aria-checked={!!state?.enabled}
      disabled={!state}
      aria-label={`Agy and Claude subscriptions: ${note}`}
      className="subs-toggle"
      title={
        state?.enabled
          ? "Subscriptions are on: Agy first, then Claude. Turn off to pause production."
          : "Subscriptions are off, so production is paused. Turn on to continue."
      }
      onClick={() =>
        state &&
        call({
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ enabled: !state?.enabled }),
        })
      }
    >
      <span className="dot" aria-hidden="true" />
      Subs: {note}
    </button>
  );
}
