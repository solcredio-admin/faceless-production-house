"use client";
import { useSend } from "../niches/Niches";

export default function Topics({ required, topics }) {
  const [send, error] = useSend();
  const channels = [...new Set(topics.map((t) => t.channel_id))];
  const decide = (t, status) => send(`/api/topics/${t.id}`, "POST", { status });
  return (
    <>
      {error && <p className="error" role="alert">{error}</p>}
      <label>
        <input type="checkbox" checked={required} onChange={(e) => send("/api/topics", "POST", { required: e.target.checked })} />{" "}
        Produce only topics I approve
      </label>
      {required && !topics.some((t) => t.status === "approved") && <p className="note">Nothing is approved, so no new videos will start.</p>}
      {topics.length === 0 && <p className="note">No topics are waiting.</p>}
      {channels.map((ch) => (
        <section key={ch}>
          <h2>{topics.find((t) => t.channel_id === ch).channel}</h2>
          <ul className="rows">
            {topics.filter((t) => t.channel_id === ch).map((t) => (
              <li key={t.id} className="acc-row">
                <span className="acc-name">{t.title} <span className="note">score {t.score}</span></span>
                <span className={`status ${t.status === "approved" ? "s-active" : "s-todo"}`}>{t.status === "approved" ? "approved" : "waiting"}</span>
                <span className="acc-actions">
                  {t.status === "approved"
                    ? <button className="link" onClick={() => decide(t, "candidate")}>Undo</button>
                    : <button className="link" onClick={() => decide(t, "approved")} aria-label={`Approve ${t.title}`}>Approve</button>}
                  <button className="link" onClick={() => decide(t, "rejected")} aria-label={`Reject ${t.title}`}>Reject</button>
                </span>
              </li>
            ))}
          </ul>
        </section>
      ))}
    </>
  );
}
