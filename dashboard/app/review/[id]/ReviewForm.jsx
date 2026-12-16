"use client";
import { useEffect, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";

const DECISIONS = {
  approve: { label: "Approve", button: "Approve video", prompt: "What's good about it?", done: "Approved" },
  revise: { label: "Revise", button: "Send back for revision", prompt: "What should change?", done: "Sent back for revision" },
  reject: { label: "Reject", button: "Reject video", prompt: "What's wrong with it?", done: "Rejected" },
};

const IN_PRODUCTION = ["ingest", "transcribe", "detect", "queued", "scripting", "script_qa", "storyboard", "tts", "subtitles", "assets", "animating",
  "rendering", "video_qa", "metadata", "staging", "revision"];

function StatusPanel({ status, statusLabel, last, labels, nextId, botRejected, reopen, busy, error }) {
  const reasons = (last?.reasons || []).map((r) => labels[r] || r).join(", ");
  let title, body;
  if (IN_PRODUCTION.includes(status)) {
    title = "Being re-made";
    body = last && last.decision === "revise"
      ? `Applying your revision notes. Current step: ${statusLabel}. It comes back to the queue once it passes QA.`
      : `Rebuilt with the latest quality changes. Current step: ${statusLabel}. It comes back to the queue once it passes QA.`;
  } else if (["approved", "scheduled", "published"].includes(status)) {
    title = statusLabel;
    body = last ? `Approved by ${last.reviewer}${reasons ? `: ${reasons}` : ""}${last.notes ? `. "${last.notes}"` : "."}` : "Approved.";
  } else if (status === "rejected") {
    title = "Rejected";
    body = last ? `By ${last.reviewer}${reasons ? `: ${reasons}` : ""}${last.notes ? `. "${last.notes}"` : "."}` : "Rejected.";
  } else if (status === "failed") {
    title = "Production failed";
    body = "This video couldn't be finished (for example, too little source material). It will not reach the queue.";
  } else {
    title = statusLabel;
    body = "";
  }
  return (
    <section className="panel" aria-live="polite">
      <h2>{title}</h2>
      {body && <p className="note">{body}</p>}
      {status === "rejected" && botRejected && (
        <>
          <p className="note">The bot made this decision automatically. You can reopen it for your own review.</p>
          {error && <p className="error" role="alert">{error}</p>}
          <button className="btn" type="button" disabled={busy} onClick={reopen}>
            {busy ? "Reopening…" : "Reopen for manual review"}
          </button>
        </>
      )}
      {nextId ? <Link className="btn" href={`/review/${nextId}?autoplay=1`}>Review the next video</Link> : <Link className="btn" href="/review">Back to the queue</Link>}
    </section>
  );
}

export default function ReviewForm({ id, status, statusLabel, tags, labels, nextId, last, botRejected }) {
  const router = useRouter();
  const [decision, setDecision] = useState("reject");
  const [picked, setPicked] = useState([]);
  const [notes, setNotes] = useState("");
  const [publishAt, setPublishAt] = useState("");  // optional; empty keeps the channel's usual slot
  const [plan, setPlan] = useState(null);           // the worker's pre-flight answer for the chosen time
  const [state, setState] = useState({ busy: false, error: null, done: null });

  const options = decision === "approve" ? tags.good : tags.bad;
  const toggle = (t) => setPicked((p) => (p.includes(t) ? p.filter((x) => x !== t) : [...p, t]));
  const choose = (d) => { setDecision(d); setPicked([]); };

  useEffect(() => {
    if (decision !== "approve") return;
    const at = publishAt ? `?at=${encodeURIComponent(new Date(publishAt).toISOString())}` : "";
    fetch(`/api/review/${id}/preflight${at}`).then((r) => (r.ok ? r.json() : null)).then(setPlan).catch(() => setPlan(null));
  }, [decision, publishAt, id]);

  // Prefixes the note with the playing video's time, e.g. "[0:12] ", so the reviser knows where the problem is.
  function stampNote() {
    const t = Math.floor(document.querySelector(".player video")?.currentTime || 0);
    const stamp = `[${Math.floor(t / 60)}:${String(t % 60).padStart(2, "0")}] `;
    setNotes((n) => (n && !n.endsWith("\n") ? `${n}\n${stamp}` : `${n}${stamp}`).slice(0, 2000));
  }

  async function reopen() {
    setState({ busy: true, error: null, done: null });
    try {
      const res = await fetch(`/api/review/${id}/reopen`, { method: "POST" });
      const body = await res.json();
      if (!res.ok) throw new Error(body.error || "Couldn't reopen this video.");
      setState({ busy: false, error: null, done: null });
      router.refresh();
    } catch (e) {
      setState({ busy: false, error: e.message, done: null });
    }
  }

  async function submit(e) {
    e.preventDefault();
    setState({ busy: true, error: null, done: null });
    const res = await fetch(`/api/review/${id}`, {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ decision, reasons: picked, notes: notes.trim() || null,
        publish_at: decision === "approve" && publishAt ? new Date(publishAt).toISOString() : null }),
    });
    const body = await res.json();
    if (!res.ok) return setState({ busy: false, error: body.error || "Couldn't save the decision.", done: null });
    // A reject moves straight on to the next video, which starts playing by itself.
    if (decision === "reject") return router.push(nextId ? `/review/${nextId}?autoplay=1` : "/review");
    setState({ busy: false, error: null, done: DECISIONS[decision].done });
    router.refresh();
  }

  if (status !== "awaiting_review" && !state.done) {
    return <StatusPanel status={status} statusLabel={statusLabel} last={last} labels={labels} nextId={nextId}
                        botRejected={botRejected} reopen={reopen} busy={state.busy} error={state.error} />;
  }
  if (state.done) {
    return (
      <section className="panel waiting" aria-live="polite">
        <h2>{state.done}</h2>
        <p className="note">Saved. The next batch will apply your feedback.</p>
        {nextId ? <Link className="btn" href={`/review/${nextId}?autoplay=1`}>Next video</Link> : <Link className="btn" href="/review">Back to the queue</Link>}
      </section>
    );
  }
  return (
    <form className="panel review-form" onSubmit={submit}>
      <h2>Your decision</h2>
      <div className="seg" role="radiogroup" aria-label="Decision">
        {Object.entries(DECISIONS).map(([k, v]) => (
          <button type="button" key={k} role="radio" aria-checked={decision === k} className={`seg-btn d-${k} ${decision === k ? "on" : ""}`} onClick={() => choose(k)}>
            {v.label}
          </button>
        ))}
      </div>
      <fieldset>
        <legend>{decision === "approve" ? "What worked" : "What didn't work"}</legend>
        <div className="chips">
          {options.map((t) => (
            <button type="button" key={t} aria-pressed={picked.includes(t)} className={picked.includes(t) ? "chip on" : "chip"} onClick={() => toggle(t)}>
              {labels[t] || t}
            </button>
          ))}
        </div>
      </fieldset>
      <label className="field">
        {DECISIONS[decision].prompt}
        <textarea rows={4} value={notes} onChange={(e) => setNotes(e.target.value)} maxLength={2000}
          placeholder={decision === "approve" ? "e.g. The bank analogy made it click." : "e.g. Opening is slow; the first fact should come sooner."} />
      </label>
      <button type="button" className="btn" onClick={stampNote}>Add a note at the current time</button>
      {decision === "approve" && (
        <label className="field">
          Publish at (optional, your local time)
          <input type="datetime-local" value={publishAt} onChange={(e) => setPublishAt(e.target.value)} />
          <span className="note">Leave empty to use the channel's usual slots. It must be at least 30 minutes away and not within 30 minutes of another post.</span>
          {plan?.next_slot && !publishAt && <span className="note">Next channel slot: {new Date(plan.next_slot).toLocaleString([], { timeZone: plan.timezone, dateStyle: "medium", timeStyle: "short" })} ({plan.timezone})</span>}
          {plan?.problems?.length > 0 && <span className="error" role="alert">This time will not work: {plan.problems.join("; ")}.</span>}
        </label>
      )}
      {state.error && <p className="error" role="alert">{state.error}</p>}
      <button className={`btn d-${decision}`} disabled={state.busy || (!picked.length && !notes.trim()) || (decision === "approve" && plan?.problems?.length > 0)}>
        {state.busy ? "Saving…" : DECISIONS[decision].button}
      </button>
      <p className="note">Pick at least one reason or write a comment.</p>
    </form>
  );
}
