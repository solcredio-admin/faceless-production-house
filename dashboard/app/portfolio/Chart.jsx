// Grafana-style time-series panel, drawn as plain SVG on the server: no chart library, no client JS. Hover a point for its value.
const W = 640, H = 190, L = 34, B = 20, T = 8;

export default function Chart({ title, data, series, bars = false, unit = "", range }) {
  const max = Math.max(1, ...data.flatMap((d) => series.map((s) => Number(d[s.key] || 0))));
  const top = max <= 4 ? 4 : Math.ceil(max / 4) * 4;
  const n = Math.max(1, data.length - 1);
  const x = (i) => L + (i / n) * (W - L - 4);
  const y = (v) => T + (1 - v / top) * (H - T - B);
  const fmt = (t) => new Date(t).toLocaleString("en-US", range === "24h" ? { hour: "numeric", minute: "2-digit" } : { month: "short", day: "numeric", hour: "numeric" });
  const bw = Math.max(1, (W - L - 4) / data.length - 1);
  const total = (s) => data.reduce((a, d) => a + Number(d[s.key] || 0), 0);
  return (
    <section className="panel chart">
      <h2>{title}</h2>
      <svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label={title}>
        {[0, 1, 2, 3, 4].map((i) => (
          <g key={i}>
            <line x1={L} x2={W - 4} y1={y((top / 4) * i)} y2={y((top / 4) * i)} className="grid" />
            <text x={L - 5} y={y((top / 4) * i) + 3} textAnchor="end">{Math.round((top / 4) * i * 100) / 100}{unit}</text>
          </g>
        ))}
        {[0, Math.floor(n / 2), n].map((i) => data[i] && <text key={i} x={x(i)} y={H - 5} textAnchor={i === 0 ? "start" : i === n ? "end" : "middle"}>{fmt(data[i].t)}</text>)}
        {series.map((s, k) => bars ? (
          data.map((d, i) => Number(d[s.key]) > 0 && (
            <rect key={i} x={x(i) - bw / 2 + (k * bw) / series.length} width={bw / series.length} y={y(d[s.key])} height={y(0) - y(d[s.key])} fill={s.color}>
              <title>{`${fmt(d.t)}: ${d[s.key]} ${s.label}`}</title>
            </rect>
          ))
        ) : (
          <g key={s.key}>
            <path d={`M${x(0)},${y(0)} ${data.map((d, i) => `L${x(i)},${y(Number(d[s.key] || 0))}`).join(" ")} L${x(data.length - 1)},${y(0)}Z`} fill={s.color} opacity="0.12" />
            <polyline points={data.map((d, i) => `${x(i)},${y(Number(d[s.key] || 0))}`).join(" ")} fill="none" stroke={s.color} strokeWidth="1.8" />
            {data.map((d, i) => <circle key={i} cx={x(i)} cy={y(Number(d[s.key] || 0))} r="6" fill="transparent"><title>{`${fmt(d.t)}: ${d[s.key]}${unit} ${s.label}`}</title></circle>)}
          </g>
        ))}
      </svg>
      <ul className="legend">
        {series.map((s) => <li key={s.key}><i style={{ background: s.color }} />{s.label}{bars ? <b> {total(s)}</b> : null}</li>)}
      </ul>
    </section>
  );
}
