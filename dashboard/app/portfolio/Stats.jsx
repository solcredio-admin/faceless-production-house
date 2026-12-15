import Link from "next/link";
import { worker } from "../../lib/worker";
import Chart from "./Chart";

const C = { produced: "#4cc38a", uploaded: "#5ab0ff", approved: "#e0a040", rejected: "#ff7066", failed: "#b36bff" };
const WIN = [["1h", "Last hour"], ["24h", "Last 24 hours"], ["7d", "Last 7 days"]];
const ROWS = [["produced", "Produced (ready for review)"], ["approved", "Approved"], ["uploaded", "Uploaded"], ["rejected", "Rejected"], ["failed", "Failed"]];

export default async function Stats({ range }) {
  let d;
  try { d = await worker(`/stats?range=${range}`); } catch (e) { return <p className="error">Couldn't load statistics: {e.message}</p>; }
  const per = (n, h) => (n / h).toFixed(n / h < 10 ? 2 : 1);
  return (
    <>
      <nav className="tabs sub" aria-label="Time range">
        {["24h", "7d"].map((r) => <Link key={r} href={`/portfolio?tab=stats&range=${r}`} className={`tab${range === r ? " on" : ""}`}>{r === "24h" ? "24 hours" : "7 days"}</Link>)}
      </nav>
      <section className="panel">
        <h2>Videos per period</h2>
        <table className="users num">
          <thead><tr><th>Stage</th>{WIN.map(([k, l]) => <th key={k}>{l}</th>)}<th>Per hour (24 h avg)</th></tr></thead>
          <tbody>
            {ROWS.map(([k, l]) => <tr key={k}><td>{l}</td>{WIN.map(([w]) => <td key={w}>{d.windows[w][k]}</td>)}<td>{per(d.windows["24h"][k], 24)}</td></tr>)}
          </tbody>
        </table>
      </section>
      <div className="chart-grid">
        <Chart range={range} title="Videos produced and uploaded per hour" bars data={d.hourly} series={[{ key: "produced", label: "produced", color: C.produced }, { key: "uploaded", label: "uploaded", color: C.uploaded }]} />
        <Chart range={range} title="Approved, rejected and failed per hour" bars data={d.hourly} series={[{ key: "approved", label: "approved", color: C.approved }, { key: "rejected", label: "rejected", color: C.rejected }, { key: "failed", label: "failed", color: C.failed }]} />
        <Chart range={range} title="Videos in production and waiting for review" data={d.gauges} series={[{ key: "in_production", label: "in production", color: C.produced }, { key: "awaiting_review", label: "awaiting review", color: C.approved }]} />
        <Chart range={range} title="Job queue and busy workers" data={d.gauges} series={[{ key: "jobs_queued", label: "queued jobs", color: C.uploaded }, { key: "jobs_running", label: "running jobs", color: C.produced }, { key: "workers_busy", label: "busy workers", color: C.approved }]} />
        <Chart range={range} title="Failed jobs per hour" bars data={d.hourly} series={[{ key: "jobs_failed", label: "failed jobs", color: C.failed }]} />
        <Chart range={range} title="Paid AI spend, rolling 24 h" unit="$" data={d.gauges} series={[{ key: "ai_usd", label: "USD", color: C.rejected }]} />
      </div>
      <section className="panel">
        <h2>Per channel</h2>
        <table className="users num">
          <thead><tr><th>Channel</th><th>Produced 24 h</th><th>Produced 7 d</th><th>Uploaded 24 h</th><th>Uploaded 7 d</th></tr></thead>
          <tbody>{d.channels.map((c) => <tr key={c.id}><td>{c.name}</td><td>{c.produced_24h}</td><td>{c.produced_7d}</td><td>{c.uploaded_24h}</td><td>{c.uploaded_7d}</td></tr>)}</tbody>
        </table>
      </section>
      <p className="note">Counts come from the permanent audit log. Queue and worker gauges are sampled every 5 minutes and kept for {d.keep_days} days, then deleted to save space.</p>
    </>
  );
}
