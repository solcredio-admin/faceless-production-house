"use client";
import { useEffect, useState } from "react";

// Global kill switch: when off, neither emeruth nor Mac invokes Claude or Agy CLI subscriptions.
export default function CliSubsToggle() {
  const [state, setState] = useState(null);
  const [failed, setFailed] = useState(false);

  async function call(options) {
    try {
      const res = await fetch("/api/cli-subs", { cache: "no-store", ...options });
      if (!res.ok) throw new Error();
      setState(await res.json());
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
      aria-label={`Claude and Agy CLI subscriptions: ${note}`}
      className="mac-toggle"
      title={
        state?.enabled
          ? "Claude & Agy CLI subscriptions are ON (round-robin). Click to kill all subscription usage."
          : "Kill switch ACTIVE: Claude & Agy CLI usage is stopped on emeruth and Mac. Videos continue using local LLM."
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
      CLI Subs: {note}
    </button>
  );
}
