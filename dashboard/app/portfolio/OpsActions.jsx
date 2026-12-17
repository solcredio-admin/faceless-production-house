"use client";
import { useState } from "react";
import { useRouter } from "next/navigation";

export function ReportActions() {
  const router = useRouter();
  const [busy, setBusy] = useState(null);
  const [notice, setNotice] = useState(null);
  const [error, setError] = useState(null);

  async function run(label, payload) {
    setBusy(label); setNotice(null); setError(null);
    try {
      const res = await fetch("/api/ops", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      const out = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error(out.error || "Request failed.");
      if (payload.action === "feed") {
        const n = Array.isArray(out.queued) ? out.queued.length : 0;
        setNotice(n ? `Feeder queued ${n} job${n === 1 ? "" : "s"}.` : "Feeder ran: nothing new to queue.");
      } else if (payload.action === "notify_test") {
        setNotice("Test alert sent to Telegram.");
      } else {
        setNotice(`Queued ${payload.kind} report job (#${out.id || "ok"}). Refresh in a moment to view.`);
      }
      router.refresh();
    } catch (e) {
      setError(e.message);
    } finally {
      setBusy(null);
    }
  }

  return (
    <div className="ops-bar">
      <div className="ops-buttons">
        <button type="button" className="btn ghost compact" disabled={!!busy} onClick={() => run("daily", { action: "report", kind: "daily" })}>
          {busy === "daily" ? "Queuing…" : "Run daily report"}
        </button>
        <button type="button" className="btn ghost compact" disabled={!!busy} onClick={() => run("weekly", { action: "report", kind: "weekly" })}>
          {busy === "weekly" ? "Queuing…" : "Run weekly report"}
        </button>
        <button type="button" className="btn ghost compact" disabled={!!busy} onClick={() => run("feed", { action: "feed" })}>
          {busy === "feed" ? "Running…" : "Run pipeline feeder"}
        </button>
        <button type="button" className="btn ghost compact" disabled={!!busy} onClick={() => run("tg", { action: "notify_test" })}>
          {busy === "tg" ? "Sending…" : "Test Telegram alert"}
        </button>
      </div>
      {error && <p className="error" role="alert">{error}</p>}
      {notice && <p className="ok-note" role="status">{notice}</p>}
    </div>
  );
}

export function ChannelQuickActions({ channelId, status }) {
  const router = useRouter();
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState(null);

  async function toggleStatus() {
    setBusy(true); setMsg(null);
    const next = status === "paused" ? "active" : "paused";
    try {
      const res = await fetch(`/api/niches/${channelId}`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ status: next }),
      });
      const out = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error(out.error || "Could not update channel.");
      setMsg(next === "paused" ? "Channel paused." : "Channel resumed.");
      router.refresh();
    } catch (e) {
      setMsg(e.message);
    } finally {
      setBusy(false);
    }
  }

  async function resetPipe() {
    if (!confirm(`Clear in-flight productions for ${channelId} and restart from fresh topics? Running jobs are left alone.`)) return;
    setBusy(true); setMsg(null);
    try {
      const res = await fetch("/api/ops", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ action: "reset_channel", channel_id: channelId }),
      });
      const out = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error(out.error || "Could not reset channel.");
      const n = Array.isArray(out.cleared) ? out.cleared.length : 0;
      setMsg(`Reset complete (${n} cleared).`);
      router.refresh();
    } catch (e) {
      setMsg(e.message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="chan-ops">
      <button type="button" className="link compact" disabled={busy} onClick={toggleStatus}>
        {status === "paused" ? "Resume channel" : "Pause channel"}
      </button>
      <button type="button" className="link compact" disabled={busy} onClick={resetPipe}>
        Reset pipeline
      </button>
      {msg && <span className="note">{msg}</span>}
    </div>
  );
}
