"use client";
import { useState } from "react";
import { useRouter } from "next/navigation";

const TIERS = [
  [1, "Tier 1 · Supervised"],
  [2, "Tier 2 · Spot-Check (10%)"],
  [3, "Tier 3 · Autonomous"],
];

export default function AutonomyControls({ channelId, tier = 2, circuitBreaker = {} }) {
  const router = useRouter();
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState(null);
  const tripped = Boolean(circuitBreaker?.tripped);

  async function patch(payload) {
    setBusy(true);
    setErr(null);
    try {
      const res = await fetch(`/api/autonomy/${channelId}`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      const out = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error(out.error || "Update failed.");
      router.refresh();
    } catch (e) {
      setErr(e.message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="autonomy-bar">
      <label className="note">
        Autonomy:
        <select
          aria-label={`Autonomy tier for ${channelId}`}
          value={tier}
          disabled={busy}
          onChange={(e) => patch({ autonomy_tier: Number(e.target.value) })}
        >
          {TIERS.map(([v, label]) => (
            <option key={v} value={v}>{label}</option>
          ))}
        </select>
      </label>
      {tripped && (
        <>
          <span className="error" role="alert">
            Circuit breaker tripped: {circuitBreaker.reason || "safety pause"}.
            {circuitBreaker.metrics?.platform_strikes ? " Needs a manual reset." : " Resumes by itself after 24 hours."}
          </span>
          <button
            type="button"
            className="chip"
            disabled={busy}
            onClick={() => patch({ reset_circuit_breaker: true })}
          >
            Reset and release held videos
          </button>
        </>
      )}
      {err && <span className="error" role="alert">{err}</span>}
    </div>
  );
}
