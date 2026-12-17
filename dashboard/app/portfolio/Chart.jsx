"use client";
import { useId, useMemo, useState } from "react";

// Interactive SVG time-series chart with crosshair and live readout; zero third-party chart deps.
const W = 640, H = 200, L = 38, R = 10, B = 24, T = 10;

function formatTime(t, range) {
  const d = new Date(t);
  if (Number.isNaN(d.getTime())) return String(t);
  if (range === "30d") return d.toLocaleDateString("en-US", { month: "short", day: "numeric" });
  if (range === "7d") return d.toLocaleString("en-US", { month: "short", day: "numeric", hour: "numeric" });
  return d.toLocaleTimeString("en-US", { hour: "numeric", minute: "2-digit" });
}

function formatVal(v, unit = "") {
  const n = Number(v || 0);
  const rounded = unit === "$" ? n.toFixed(2) : Math.round(n * 100) / 100;
  return unit === "$" ? `$${rounded}` : `${rounded}${unit}`;
}

export default function Chart({ title, subtitle, data = [], series = [], bars = false, unit = "", range = "24h" }) {
  const [hoverIdx, setHoverIdx] = useState(null);
  const uid = useId().replace(/:/g, "");

  const stats = useMemo(() => {
    const vals = data.flatMap((d) => series.map((s) => Number(d[s.key] || 0)));
    const rawMax = Math.max(0, ...vals);
    const top = rawMax <= 4 ? (unit === "$" ? Math.max(0.1, Math.ceil(rawMax * 10) / 10) : 4)
      : Math.ceil(rawMax / 4) * 4;
    const totals = Object.fromEntries(series.map((s) => [s.key, data.reduce((a, d) => a + Number(d[s.key] || 0), 0)]));
    const peaks = Object.fromEntries(series.map((s) => [s.key, Math.max(0, ...data.map((d) => Number(d[s.key] || 0)))]));
    const latest = data.length ? data[data.length - 1] : null;
    return { rawMax, top, totals, peaks, latest };
  }, [data, series, unit]);

  const count = data.length;
  const n = Math.max(1, count - 1);
  const plotW = W - L - R;
  const plotH = H - T - B;
  const x = (i) => (count <= 1 ? L + plotW / 2 : L + (i / n) * plotW);
  const y = (v) => T + (1 - Math.min(1, Number(v || 0) / (stats.top || 1))) * plotH;
  const bw = Math.max(2, Math.min(22, plotW / Math.max(count, 1) - 2));
  const active = hoverIdx != null && data[hoverIdx] ? data[hoverIdx] : null;

  function onPointerMove(e) {
    if (!count) return;
    const rect = e.currentTarget.getBoundingClientRect();
    const px = ((e.clientX - rect.left) / rect.width) * W;
    const rel = Math.max(0, Math.min(1, (px - L) / plotW));
    setHoverIdx(Math.round(rel * (count - 1)));
  }

  return (
    <section className="panel chart">
      <header className="chart-head">
        <div>
          <h2>{title}</h2>
          {subtitle && <p className="chart-sub">{subtitle}</p>}
        </div>
        <div className="chart-readout" aria-live="polite">
          {active ? (
            <>
              <span className="chart-time">{formatTime(active.t, range)}</span>
              {series.map((s) => (
                <span key={s.key} className="chart-val">
                  <i style={{ background: s.color }} />
                  <b>{formatVal(active[s.key], unit)}</b>
                </span>
              ))}
            </>
          ) : (
            <span className="chart-time">
              {bars
                ? `Peak ${formatVal(Math.max(0, ...Object.values(stats.peaks)), unit)}`
                : stats.latest
                  ? `Now ${formatVal(stats.latest[series[0]?.key], unit)} · Peak ${formatVal(stats.peaks[series[0]?.key], unit)}`
                  : "No samples yet"}
            </span>
          )}
        </div>
      </header>

      {count === 0 ? (
        <p className="note chart-empty">No data recorded in this time window yet.</p>
      ) : (
        <svg
          viewBox={`0 0 ${W} ${H}`}
          role="img"
          aria-label={title}
          onPointerMove={onPointerMove}
          onPointerLeave={() => setHoverIdx(null)}
        >
          <defs>
            {series.map((s) => (
              <linearGradient key={s.key} id={`g-${uid}-${s.key}`} x1="0" y1="0" x2="0" y2="1">
                <stop offset="0%" stopColor={s.color} stopOpacity="0.28" />
                <stop offset="100%" stopColor={s.color} stopOpacity="0.02" />
              </linearGradient>
            ))}
          </defs>
          {[0, 1, 2, 3, 4].map((i) => {
            const val = (stats.top / 4) * i;
            return (
              <g key={i}>
                <line x1={L} x2={W - R} y1={y(val)} y2={y(val)} className="grid" />
                <text x={L - 6} y={y(val) + 3} textAnchor="end">{formatVal(val, unit)}</text>
              </g>
            );
          })}
          {[0, Math.floor(n / 3), Math.floor((2 * n) / 3), n]
            .filter((idx, pos, arr) => arr.indexOf(idx) === pos && data[idx])
            .map((i) => (
              <text key={i} x={x(i)} y={H - 6} textAnchor={i === 0 ? "start" : i === n ? "end" : "middle"}>
                {formatTime(data[i].t, range)}
              </text>
            ))}

          {series.map((s, k) => bars ? (
            <g key={s.key}>
              {data.map((d, i) => {
                const v = Number(d[s.key] || 0);
                if (v <= 0) return null;
                const w = Math.max(1.5, bw / series.length - 0.5);
                const bx = x(i) - bw / 2 + (k * bw) / series.length;
                const by = y(v);
                return (
                  <rect
                    key={i}
                    x={bx}
                    width={w}
                    y={by}
                    height={Math.max(1, y(0) - by)}
                    rx={Math.min(2, w / 2)}
                    fill={s.color}
                    opacity={hoverIdx == null || hoverIdx === i ? 0.92 : 0.45}
                  />
                );
              })}
            </g>
          ) : (
            <g key={s.key}>
              {count > 1 && (
                <path
                  d={`M${x(0)},${y(0)} ${data.map((d, i) => `L${x(i)},${y(d[s.key])}`).join(" ")} L${x(count - 1)},${y(0)}Z`}
                  fill={`url(#g-${uid}-${s.key})`}
                />
              )}
              <polyline
                points={data.map((d, i) => `${x(i)},${y(d[s.key])}`).join(" ")}
                fill="none"
                stroke={s.color}
                strokeWidth="2"
                strokeLinejoin="round"
                strokeLinecap="round"
              />
            </g>
          ))}

          {active && (
            <g className="chart-cursor" pointerEvents="none">
              <line x1={x(hoverIdx)} x2={x(hoverIdx)} y1={T} y2={H - B} stroke="var(--mute)" strokeDasharray="3 3" strokeWidth="1" />
              {!bars && series.map((s) => (
                <circle key={s.key} cx={x(hoverIdx)} cy={y(active[s.key])} r="3.6" fill={s.color} stroke="var(--slate)" strokeWidth="1.5" />
              ))}
            </g>
          )}
        </svg>
      )}

      <ul className="legend">
        {series.map((s) => (
          <li key={s.key}>
            <i style={{ background: s.color }} />
            <span>{s.label}</span>
            {bars ? <b>{formatVal(stats.totals[s.key], unit)}</b> : stats.latest ? <b>{formatVal(stats.latest[s.key], unit)}</b> : null}
          </li>
        ))}
      </ul>
    </section>
  );
}
