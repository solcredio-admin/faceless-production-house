import { worker } from "../../lib/worker";

export const dynamic = "force-dynamic";
export const metadata = { title: "Reports and alerts" };

export default async function Reports() {
  let d, error = null;
  try { d = await worker("/reports"); } catch (e) { error = e.message; }
  if (error) return <main><h1>Reports</h1><p className="error">Couldn't reach the worker: {error}</p></main>;
  const open = d.alerts.filter((a) => a.state === "open");
  return (
    <main>
      <header className="masthead small">
        <h1>Reports and alerts</h1>
        <p className="lede">A daily report at 20:00 and a weekly business report on Mondays at 09:00 (Manila), also sent to Telegram. The watchdog checks everything every 10 minutes.</p>
      </header>
      <section>
        <h2>Watchdog</h2>
        {open.length === 0 ? <p className="note">Everything is healthy.</p> : (
          <ul className="checks">{open.map((a) => <li key={a.key} className="bad"><span>Open</span>{a.message}</li>)}</ul>
        )}
        {d.alerts.some((a) => a.state === "resolved") && (
          <ul className="plain small">
            {d.alerts.filter((a) => a.state === "resolved").slice(0, 8).map((a) => (
              <li key={a.key}>Resolved: {a.message} ({new Date(a.updated_at).toLocaleString()})</li>
            ))}
          </ul>
        )}
      </section>
      <section>
        <h2>Reports</h2>
        {d.reports.length === 0 ? <p className="note">The first daily report arrives at 20:00 Manila time.</p> : (
          <div className="chan-grid">
            {d.reports.map((r) => (
              <article key={`${r.kind}-${r.period}`} className="panel">
                <h3>{r.kind === "weekly" ? "Weekly" : "Daily"} report · {r.period}</h3>
                <pre className="desc">{r.body}</pre>
              </article>
            ))}
          </div>
        )}
      </section>
    </main>
  );
}
