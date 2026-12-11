import { worker, TAG_LABELS } from "../../lib/worker";
import NicheAccounts from "./NicheAccounts";

export const dynamic = "force-dynamic";
export const metadata = { title: "Channel portfolio" };

const CLASS_NOTE = {
  GROW: "Strong evidence: scale production.", OPTIMIZE: "Some interest: keep testing hooks, formats and topics.",
  PAUSE: "Underperforming: production paused or recommended to pause.", INSUFFICIENT_DATA: "Not enough published videos to judge yet.",
};
const FUNNEL = ["scripting", "storyboard", "tts", "subtitles", "assets", "animating", "rendering", "video_qa", "metadata", "staging",
  "awaiting_review", "approved", "scheduled", "published", "rejected", "failed"];

export default async function Portfolio() {
  let d, niches = [], error = null;
  try { [d, { niches }] = await Promise.all([worker("/portfolio"), worker("/niches")]); } catch (e) { error = e.message; }
  if (error) return <main><h1>Channel portfolio</h1><p className="error">Couldn't reach the worker: {error}</p></main>;
  const t = d.totals;
  const inPipe = (p) => FUNNEL.slice(0, 10).reduce((n, s) => n + (p[s] || 0), 0);
  return (
    <main>
      <header className="masthead small">
        <h1>Channel portfolio</h1>
        <p className="lede">Each channel learns on its own: from your reviews now, and from views, retention and revenue once videos are published.</p>
      </header>
      <dl className="totals">
        <div><dt>Videos rendered</dt><dd>{t.videos_rendered}</dd></div>
        <div><dt>Waiting for review</dt><dd>{t.awaiting_review}</dd></div>
        <div><dt>Ready in last 24 h</dt><dd>{t.ready_last_24h}</dd></div>
        <div><dt>Published</dt><dd>{t.published}</dd></div>
        <div><dt>Paid AI spend</dt><dd>${t.paid_ai_usd.toFixed(2)}</dd></div>
        <div><dt>Review storage</dt><dd>{t.nas ? `${Number(t.nas.review_gb).toFixed(1)} / 100 GB` : "–"}</dd></div>
      </dl>
      {d.styles?.length > 0 && (
        <section className="panel">
          <h2>Visual styles</h2>
          <table className="users">
            <thead><tr><th>Style</th><th>Videos</th><th>Approved</th><th>Not approved</th><th>Approval rate</th><th>7-day audience score</th></tr></thead>
            <tbody>
              {d.styles.map((s) => (
                <tr key={s.id}>
                  <td>{s.id}</td><td>{s.videos}</td><td>{s.approved}</td><td>{s.not_approved}</td>
                  <td>{s.approval_pct == null ? "not reviewed" : `${s.approval_pct}%`}</td>
                  <td>{s.audience_score == null ? "no data" : `${s.audience_score} / 100 (${s.audience_videos})`}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </section>
      )}
      <div className="chan-grid">
        {d.channels.map((c) => {
          const dec = c.decisions || {};
          const niche = niches.find((n) => n.id === c.id);
          const reviewed = (dec.approve || 0) + (dec.revise || 0) + (dec.reject || 0);
          return (
            <section key={c.id} className="panel chan">
              <header className="chan-head">
                <h2>{c.name}</h2>
                <span className={`status s-${c.status === "active" ? "done" : c.status === "paused" ? "blocked" : "todo"}`}>{c.status}</span>
              </header>
              {c.pause_reason && <p className="error">Paused: {c.pause_reason}</p>}
              {niche && (
                <>
                  <h3>Top videos ({niche.uploaded} uploaded)</h3>
                  {niche.top.length ? (
                    <ol className="plain small">
                      {niche.top.map((v, i) => (
                        <li key={`${v.url}-${i}`}>
                          {v.url ? <a href={v.url} target="_blank" rel="noreferrer">{v.title}</a> : v.title}
                          <span className="note"> {v.views == null ? "no view data yet" : `${v.views.toLocaleString("en-US")} views (${v.bucket} reading)`} · uploaded {v.days === 0 ? "today" : `${v.days} day${v.days === 1 ? "" : "s"} ago`}</span>
                        </li>
                      ))}
                    </ol>
                  ) : <p className="note">Nothing uploaded yet.</p>}
                  <NicheAccounts niche={niche} />
                </>
              )}
              <h3>Verdict</h3>
              <p><strong>{c.review?.class?.replace("_", " ") || "Not reviewed yet"}</strong>{c.review ? `: ${CLASS_NOTE[c.review.class]}` : ""}</p>
              {c.review?.reasons?.length > 0 && <p className="note">{c.review.reasons.join("; ")}</p>}
              <h3>Pipeline</h3>
              <p className="note">
                {inPipe(c.productions)} in production · {c.productions.awaiting_review || 0} waiting for you · {c.productions.approved || 0} approved ·
                {" "}{c.productions.published || 0} published · {c.productions.rejected || 0} rejected · {c.topics_ready} researched topics ready
              </p>
              <h3>Your reviews</h3>
              {reviewed ? (
                <>
                  <p className="note">{dec.approve || 0} approved · {dec.revise || 0} revise · {dec.reject || 0} rejected</p>
                  <p className="note">{c.reasons.map(([r, n]) => `${TAG_LABELS[r] || r} ×${n}`).join(", ")}</p>
                </>
              ) : <p className="note">No reviews yet.</p>}
              <h3>What it's learning</h3>
              <ul className="plain small">
                {Object.entries(c.learning).map(([col, v]) => {
                  const what = { template: "Template", hook_type: "Hook", persona: "Writer persona" }[col] || col;
                  const nice = (a) => String(a).replaceAll("_", " ");
                  return (
                    <li key={col}>
                      <strong>{what}:</strong>{" "}
                      {v.leading ? `leading with ${nice(v.leading.arm)} (${v.leading.wins} wins, ${v.leading.losses} losses)` : "no clear winner yet"}
                      {v.avoiding ? `; avoiding ${nice(v.avoiding.arm)} (${v.avoiding.losses} losses)` : ""}
                      {v.untested.length ? `; still testing ${v.untested.map(nice).join(", ")}` : ""}
                    </li>
                  );
                })}
              </ul>
              <p className="note">QA taste: {c.qa ? `${c.qa.min_words}–${c.qa.max_words} words, hook ≤ ${c.qa.max_hook_words} words, specificity ≥ ${c.qa.min_specificity}` : "default"} · voice {c.voice}</p>
              <h3>Audience</h3>
              {c.audience ? (
                <p className="note">
                  {c.audience.videos_7d} videos with 7-day data · median {Math.round(c.audience.median_views_7d)} views
                  {c.audience.est_revenue_usd != null ? ` · YouTube estimated revenue $${Number(c.audience.est_revenue_usd).toFixed(2)} (estimate, not earnings)` : ""}
                </p>
              ) : <p className="note">No published videos yet. Analytics start with the first upload.</p>}
            </section>
          );
        })}
      </div>
    </main>
  );
}
