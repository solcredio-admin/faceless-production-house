"use client";
import { useEffect, useState } from "react";
import { byProvider, clock, productionStatus, PROVIDERS, week } from "../lib/usage.mjs";

const compact = new Intl.NumberFormat("en-US", { notation: "compact", maximumFractionDigits: 1 });
const fmt = (n) => compact.format(n || 0);
const pct = (v) => `${Math.round(v * 100)}%`;
const slot = (p) => `u-${PROVIDERS.indexOf(p)}`;
const dayName = (day, options) => new Date(`${day}T00:00:00Z`).toLocaleDateString("en-US", { timeZone: "UTC", ...options });

function Meter({ lane, label, data }) {
  const { used = null, resets_at, pace = null } = data || {};
  const resets = clock(resets_at);
  const width = (v) => `${Math.min(1, Math.max(0, v)) * 100}%`;
  const text = used == null ? "no reading yet" : `${pct(used)} used${pace == null ? "" : `, pace ${pct(pace)}`}`;
  return (
    <div className="u-meter">
      <p><span>{label}</span><b>{text}</b></p>
      <div className="u-track" role="meter" aria-label={`${lane}, ${label}`} aria-valuemin={0} aria-valuemax={100}
        aria-valuenow={Math.min(100, Math.round((used || 0) * 100))} aria-valuetext={text}>
        <span className={used >= 1 ? "full" : used >= 0.8 ? "high" : undefined} style={{ width: width(used || 0) }} />
        {pace != null && <i style={{ left: width(pace) }} />}
      </div>
      {resets && <small>resets {resets}</small>}
    </div>
  );
}

function WeekChart({ days }) {
  const [active, setActive] = useState(null);
  const max = Math.max(1, ...days.map((d) => d.total));
  const used = PROVIDERS.filter((p) => days.some((d) => d.sums[p]));
  const shown = days.find((d) => d.day === active);
  const parts = (d) => used.filter((p) => d.sums[p]).map((p) => `${p} ${fmt(d.sums[p])}`).join(", ") || "no tokens";
  if (!used.length) return <p className="note">No tokens used in the last 7 days.</p>;
  return (
    <>
      <ol className="u-week" onPointerLeave={() => setActive(null)}>
        {days.map((d) => (
          <li key={d.day} tabIndex={0} aria-label={`${dayName(d.day, { weekday: "long" })}: ${parts(d)}`}
            onPointerEnter={() => setActive(d.day)} onFocus={() => setActive(d.day)} onBlur={() => setActive(null)}>
            <span className="u-stack">
              <small>{d.total ? fmt(d.total) : "0"}</small>
              {used.toReversed().filter((p) => d.sums[p]).map((p) => <i key={p} className={slot(p)} style={{ height: `${(d.sums[p] / max) * 4.5}rem` }} />)}
            </span>
            <small>{dayName(d.day, { weekday: "short" })}</small>
          </li>
        ))}
      </ol>
      <ul className="legend">{used.map((p) => <li key={p}><i className={slot(p)} />{p}</li>)}</ul>
      <p className="chart-sub">{shown ? `${dayName(shown.day, { month: "short", day: "numeric" })}: ${parts(shown)}` : "Point at or tab to a day for its split."}</p>
    </>
  );
}

const WHY = { "5h limit": "5-hour limit reached", "weekly pace": "Over the weekly pace", cooldown: "Cooling down" };

function Details({ data }) {
  const { bridge, render } = data;
  const windows = [["Last 5 hours", data.tokens?.last_5h], ["Today", data.tokens?.today], ["7 days", data.tokens?.last_7d]].map(([label, rows]) => [label, byProvider(rows)]);
  const providers = PROVIDERS.filter((p) => windows.some(([, sums]) => p in sums));
  return (
    <div className="u-grid">
      <section>
        <h2>Limits</h2>
        {bridge?.lanes?.length ? bridge.lanes.map((l) => (
          <div key={l.id} className="u-lane">
            <h3>{l.name}<span className={`status ${l.open ? "s-active" : "s-paused"}`}>{l.open ? "Available" : WHY[l.why] || "Unavailable"}</span></h3>
            <Meter lane={l.name} label="5 hours" data={l.windows?.["5h"]} />
            <Meter lane={l.name} label="Week" data={l.windows?.weekly} />
          </div>
        )) : <p className="note">No limit readings yet.</p>}
        {bridge?.lanes?.some((l) => l.windows?.weekly?.pace != null) && <p className="chart-sub">The line on a weekly bar is the pace: how much may be used by now so uploads last all week.</p>}
        {clock(bridge?.checked_at) && <p className="chart-sub">Limits checked {clock(bridge.checked_at)}</p>}
      </section>
      <section>
        <h2>Tokens</h2>
        {providers.length ? (
          <table className="users u-table">
            <thead><tr><th scope="col">Used by</th>{windows.map(([label]) => <th key={label} scope="col">{label}</th>)}</tr></thead>
            <tbody>{providers.map((p) => <tr key={p}><th scope="row">{p}</th>{windows.map(([label, sums]) => <td key={label}>{fmt(sums[p])}</td>)}</tr>)}</tbody>
          </table>
        ) : <p className="note">No tokens used yet.</p>}
        <h3>Tokens per day</h3>
        <WeekChart days={week(data.daily, new Date().toLocaleDateString("en-CA"))} />
        {data.per_video != null && <p className="chart-sub">About {fmt(data.per_video)} tokens per video</p>}
        {render && (
          <>
            <h3>Rendering</h3>
            <p className="u-render">{render.running ? `Now: ${render.running}` : "Nothing rendering"}. {render.queue || 0} waiting, {render.done_24h || 0} done in 24 hours{render.avg_minutes != null && `, about ${Math.round(render.avg_minutes)} min each`}</p>
          </>
        )}
      </section>
    </div>
  );
}

export default function UsagePanel() {
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);
  const [subsOn, setSubsOn] = useState(true);
  useEffect(() => {
    let alive = true;
    const load = async () => {
      try {
        const res = await fetch("/api/usage", { cache: "no-store" });
        const body = await res.json();
        if (!res.ok) throw new Error(body.error);
        if (alive) { setData(body); setError(null); }
      } catch (e) {
        if (alive) setError(e.message || "no answer");
      }
    };
    const subs = (e) => setSubsOn(e.detail);   // sent by the header switch
    load();
    const timer = setInterval(load, 60000);
    window.addEventListener("cli-subs", subs);
    return () => { alive = false; clearInterval(timer); window.removeEventListener("cli-subs", subs); };
  }, []);

  const status = data ? productionStatus(data.bridge, subsOn) : { state: "unknown", text: error ? "Usage unavailable" : "Checking usage" };
  const today = Object.values(byProvider(data?.tokens?.today)).reduce((a, b) => a + b, 0);
  return (
    <details className="usage">
      <summary>
        <span className={`u-dot ${status.state}`} aria-hidden="true" />
        <span role="status">{status.text}</span>
        <span className="u-sum">{data && `${fmt(today)} tokens today`}</span>
      </summary>
      <div className="u-body">
        {error && <p className="error">Can't refresh usage right now: {error}</p>}
        {data?.error && <p className="error">Some figures are missing: {data.error}</p>}
        {data ? <Details data={data} /> : !error && <p className="note">Loading usage…</p>}
      </div>
    </details>
  );
}
