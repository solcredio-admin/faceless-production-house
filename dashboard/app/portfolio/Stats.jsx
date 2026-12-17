import Link from "next/link";
import { worker, TAG_LABELS } from "../../lib/worker";
import { taskLabel } from "../world/state.mjs";
import Chart from "./Chart";

const C = { produced: "#4cc38a", uploaded: "#5ab0ff", approved: "#e0a040", rejected: "#ff7066", failed: "#b36bff" };
const WIN = [["1h", "Last hour"], ["24h", "Last 24 hours"], ["7d", "Last 7 days"], ["30d", "Last 30 days"]];
const ROWS = [["produced", "Produced (ready for review)"], ["approved", "Approved"], ["uploaded", "Uploaded"], ["rejected", "Rejected"], ["failed", "Failed"]];
const PIPE_STAGES = [
  ["scripting", "Script"], ["storyboard", "Storyboard"], ["tts", "Voice"], ["subtitles", "Subtitles"],
  ["assets", "Assets"], ["animating", "Animate"], ["rendering", "Render"], ["video_qa", "QA"],
  ["metadata", "Metadata"], ["staging", "Staging"], ["awaiting_review", "Review"],
  ["approved", "Approved"], ["scheduled", "Scheduled"], ["published", "Published"],
];

const fmtDuration = (s) => {
  if (s == null) return "–";
  if (s < 60) return `${s.toFixed(0)}s`;
  return `${Math.floor(s / 60)}m ${Math.round(s % 60)}s`;
};

export default async function Stats({ range }) {
  let d;
  try { d = await worker(`/stats?range=${range}`); } catch (e) { return <p className="error">Couldn't load statistics: {e.message}</p>; }

  const activeWins = WIN.filter(([k]) => d.windows?.[k]);
  const selWin = d.windows?.[range] || d.windows?.["24h"] || { produced: 0, approved: 0, rejected: 0, failed: 0, uploaded: 0 };
  const decided = (selWin.approved || 0) + (selWin.rejected || 0);
  const approvalPct = decided > 0 ? Math.round((100 * (selWin.approved || 0)) / decided) : null;
  const rangeHours = range === "30d" ? 720 : range === "7d" ? 168 : 24;
  const perDay = (n) => ((n / rangeHours) * 24).toFixed(1);
  const per = (n, h) => (n / h).toFixed(n / h < 10 ? 2 : 1);

  const stageHealth = d.stage_health || [];
  const totalJobsDone = stageHealth.reduce((a, s) => a + (s.done || 0), 0);
  const totalJobsFail = stageHealth.reduce((a, s) => a + (s.failed || 0), 0);
  const jobSuccessPct = totalJobsDone + totalJobsFail > 0 ? Math.round((100 * totalJobsDone) / (totalJobsDone + totalJobsFail)) : null;

  const human = d.reviews?.human || {};
  const bot = d.reviews?.bot || {};
  const reasons = d.reviews?.reasons || [];
  const maxReason = Math.max(1, ...reasons.map(([, n]) => n));
  const visuals = d.visuals || {};
  const blenderCount = visuals.blender || 0;
  const stockCount = visuals.stock || 0;
  const visTotal = blenderCount + stockCount;
  const stepLabel = d.step === "day" ? "per day" : "per hour";

  return (
    <>
      <nav className="tabs sub" aria-label="Time range">
        {[["24h", "24 hours"], ["7d", "7 days"], ["30d", "30 days"]].map(([r, label]) => (
          <Link key={r} href={`/portfolio?tab=stats&range=${r}`} className={`tab${range === r ? " on" : ""}`}>{label}</Link>
        ))}
      </nav>

      <dl className="totals stats-kpis">
        <div>
          <dt>Approval rate ({range})</dt>
          <dd>{approvalPct != null ? `${approvalPct}%` : "–"}</dd>
          <span className="kpi-sub">{selWin.approved || 0} approved · {selWin.rejected || 0} rejected</span>
        </div>
        <div>
          <dt>Production pace ({range})</dt>
          <dd>{perDay(selWin.produced || 0)}/day</dd>
          <span className="kpi-sub">{selWin.produced || 0} ready · {selWin.uploaded || 0} uploaded</span>
        </div>
        <div>
          <dt>Job reliability ({range})</dt>
          <dd>{jobSuccessPct != null ? `${jobSuccessPct}%` : "–"}</dd>
          <span className="kpi-sub">{totalJobsDone.toLocaleString()} done · {totalJobsFail} failed</span>
        </div>
        <div>
          <dt>Review split ({range})</dt>
          <dd>{(human.approve || 0) + (human.reject || 0) + (human.revise || 0)} / {(bot.approve || 0) + (bot.reject || 0)}</dd>
          <span className="kpi-sub">Human vs Review Bot decisions</span>
        </div>
        <div>
          <dt>Visuals mix ({range})</dt>
          <dd>{visTotal > 0 ? `${Math.round((100 * blenderCount) / visTotal)}% 3D` : "–"}</dd>
          <span className="kpi-sub">{blenderCount} Blender (Mac) · {stockCount} Stock (VM)</span>
        </div>
      </dl>

      {d.pipeline && (
        <section className="panel">
          <h2>Live pipeline distribution</h2>
          <ol className="funnel">
            {PIPE_STAGES.map(([code, label]) => {
              const count = d.pipeline[code] || 0;
              return (
                <li key={code} className={count > 0 ? "on" : undefined}>
                  <span>{label}</span>
                  <strong>{count}</strong>
                </li>
              );
            })}
          </ol>
        </section>
      )}

      <div className="chart-grid">
        <Chart range={range} title={`Videos produced and uploaded ${stepLabel}`} subtitle="Hover any point to inspect exact counts" bars data={d.hourly} series={[{ key: "produced", label: "produced", color: C.produced }, { key: "uploaded", label: "uploaded", color: C.uploaded }]} />
        <Chart range={range} title={`Approved, rejected and failed ${stepLabel}`} subtitle="Decision outcomes over time" bars data={d.hourly} series={[{ key: "approved", label: "approved", color: C.approved }, { key: "rejected", label: "rejected", color: C.rejected }, { key: "failed", label: "failed", color: C.failed }]} />
        <Chart range={range} title="Videos in production and waiting for review" subtitle="5-minute sampled backlog" data={d.gauges} series={[{ key: "in_production", label: "in production", color: C.produced }, { key: "awaiting_review", label: "awaiting review", color: C.approved }]} />
        <Chart range={range} title="Job queue and busy workers" subtitle="Queue pressure vs active concurrency" data={d.gauges} series={[{ key: "jobs_queued", label: "queued jobs", color: C.uploaded }, { key: "jobs_running", label: "running jobs", color: C.produced }, { key: "workers_busy", label: "busy workers", color: C.approved }]} />
        <Chart range={range} title={`Failed jobs ${stepLabel}`} subtitle="Dead-lettered and failed stage runs" bars data={d.hourly} series={[{ key: "jobs_failed", label: "failed jobs", color: C.failed }]} />
        <Chart range={range} title="Paid AI spend, rolling 24 h" subtitle="Logged external API spend" unit="$" data={d.gauges} series={[{ key: "ai_usd", label: "USD", color: C.rejected }]} />
      </div>

      <section className="panel">
        <h2>Videos per period</h2>
        <div className="scroll" tabIndex={0}>
          <table className="users num">
            <thead>
              <tr>
                <th>Stage</th>
                {activeWins.map(([k, l]) => <th key={k}>{l}</th>)}
                <th>Per hour (24 h avg)</th>
              </tr>
            </thead>
            <tbody>
              {ROWS.map(([k, l]) => (
                <tr key={k}>
                  <td>{l}</td>
                  {activeWins.map(([w]) => <td key={w}>{d.windows[w][k]}</td>)}
                  <td>{per(d.windows["24h"][k], 24)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      <section className="panel">
        <h2>Channel performance breakdown</h2>
        <div className="scroll" tabIndex={0}>
          <table className="users num">
            <thead>
              <tr>
                <th>Channel</th>
                <th>Prod 24h</th>
                <th>Prod 7d</th>
                {d.channels?.[0]?.produced_30d !== undefined && <th>Prod 30d</th>}
                <th>Up 24h</th>
                <th>Up 7d</th>
                {d.channels?.[0]?.approved_7d !== undefined && <th>7d Approval</th>}
                {d.channels?.[0]?.views_7d !== undefined && <th>7d Views</th>}
                {d.channels?.[0]?.avg_view_pct_7d !== undefined && <th>Avg Viewed</th>}
                {d.channels?.[0]?.hook_retention_7d !== undefined && <th>Hook Ret.</th>}
                {d.channels?.[0]?.revenue_7d !== undefined && <th>7d Est. Rev</th>}
              </tr>
            </thead>
            <tbody>
              {(d.channels || []).map((c) => {
                const dec7 = (c.approved_7d || 0) + (c.rejected_7d || 0);
                const app7 = dec7 > 0 ? `${Math.round((100 * c.approved_7d) / dec7)}%` : "–";
                return (
                  <tr key={c.id}>
                    <td><strong>{c.id}</strong> {c.name}</td>
                    <td>{c.produced_24h}</td>
                    <td>{c.produced_7d}</td>
                    {c.produced_30d !== undefined && <td>{c.produced_30d}</td>}
                    <td>{c.uploaded_24h}</td>
                    <td>{c.uploaded_7d}</td>
                    {c.approved_7d !== undefined && <td>{app7}</td>}
                    {c.views_7d !== undefined && <td>{Number(c.views_7d || 0).toLocaleString()}</td>}
                    {c.avg_view_pct_7d !== undefined && <td>{c.avg_view_pct_7d != null ? `${c.avg_view_pct_7d}%` : "–"}</td>}
                    {c.hook_retention_7d !== undefined && <td>{c.hook_retention_7d != null ? `${c.hook_retention_7d}%` : "–"}</td>}
                    {c.revenue_7d !== undefined && <td>${Number(c.revenue_7d || 0).toFixed(2)}</td>}
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      </section>

      <div className="cols even">
        {stageHealth.length > 0 && (
          <section className="panel">
            <h2>Worker stage health &amp; latency ({range})</h2>
            <div className="scroll" tabIndex={0}>
              <table className="users num">
                <thead>
                  <tr><th>Stage</th><th>Queued</th><th>Running</th><th>Done</th><th>Failed</th><th>Avg time</th></tr>
                </thead>
                <tbody>
                  {stageHealth.map((s) => (
                    <tr key={s.kind}>
                      <td>{taskLabel(s.kind)} <code>{s.kind}</code></td>
                      <td>{s.queued}</td>
                      <td>{s.running}</td>
                      <td>{s.done}</td>
                      <td className={s.failed > 0 ? "error" : undefined}>{s.failed}</td>
                      <td>{fmtDuration(s.avg_s)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </section>
        )}

        {reasons.length > 0 && (
          <section className="panel">
            <h2>Top review reasons ({range})</h2>
            <ul className="reason-bars">
              {reasons.map(([code, count]) => (
                <li key={code}>
                  <div className="rb-head">
                    <span>{TAG_LABELS[code] || code.replaceAll("_", " ")}</span>
                    <strong>{count}</strong>
                  </div>
                  <div className="rb-track"><span style={{ width: `${Math.max(4, Math.round((100 * count) / maxReason))}%` }} /></div>
                </li>
              ))}
            </ul>
          </section>
        )}
      </div>

      <p className="note">Counts come from the permanent audit log. Queue and worker gauges are sampled every 5 minutes and kept for {d.keep_days} days, then deleted to save space.</p>
    </>
  );
}
