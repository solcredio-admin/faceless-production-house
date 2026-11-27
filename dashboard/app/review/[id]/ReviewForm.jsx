"use client";
import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";

const DECISIONS = {
  approve: { label: "Approve", button: "Approve video", prompt: "What's good about it?", done: "Approved" },
  revise: { label: "Revise", button: "Send back for revision", prompt: "What should change?", done: "Sent back for revision" },
  reject: { label: "Reject", button: "Reject video", prompt: "What's wrong with it?", done: "Rejected" },
};

export default function ReviewForm({ id, status, tags, labels, nextId }) {
  const router = useRouter();
  const [decision, setDecision] = useState("approve");
  const [picked, setPicked] = useState([]);
  const [notes, setNotes] = useState("");
  const [reviewer, setReviewer] = useState("");
  const [state, setState] = useState({ busy: false, error: null, done: null });

  useEffect(() => setReviewer(localStorage.getItem("fph-reviewer") || ""), []);
  const options = decision === "approve" ? tags.good : tags.bad;
  const toggle = (t) => setPicked((p) => (p.includes(t) ? p.filter((x) => x !== t) : [...p, t]));
  const choose = (d) => { setDecision(d); setPicked([]); };

  async function submit(e) {
    e.preventDefault();
    setState({ busy: true, error: null, done: null });
    localStorage.setItem("fph-reviewer", reviewer);
    const res = await fetch(`/api/review/${id}`, {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ decision, reasons: picked, notes: notes.trim() || null, reviewer: reviewer.trim() }),
    });
    const body = await res.json();
    if (!res.ok) return setState({ busy: false, error: body.error || "Couldn't save the decision.", done: null });
    setState({ busy: false, error: null, done: DECISIONS[decision].done });
    router.refresh();
  }

  if (status !== "awaiting_review" && !state.done) {
    return <section className="panel"><h2>Decision recorded</h2><p className="note">This video is no longer waiting for review.</p></section>;
  }
  if (state.done) {
    return (
      <section className="panel waiting" aria-live="polite">
        <h2>{state.done}</h2>
        <p className="note">Saved. The next batch will apply your feedback.</p>
        {nextId ? <a className="btn" href={`/review/${nextId}`}>Next video</a> : <a className="btn" href="/review">Back to the queue</a>}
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
      <label className="field">
        Your name
        <input value={reviewer} onChange={(e) => setReviewer(e.target.value)} required maxLength={100} />
      </label>
      {state.error && <p className="error" role="alert">{state.error}</p>}
      <button className={`btn d-${decision}`} disabled={state.busy || (!picked.length && !notes.trim())}>
        {state.busy ? "Saving…" : DECISIONS[decision].button}
      </button>
      <p className="note">Pick at least one reason or write a comment.</p>
    </form>
  );
}
