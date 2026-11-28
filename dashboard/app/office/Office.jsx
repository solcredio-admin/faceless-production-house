"use client";
import { useEffect, useState } from "react";

// 2.5D isometric office. Every bot is a real worker; its place and mood come from live signals (no AI tokens).
const TW = 64, TH = 32, OX = 440, OY = 64, GX = 16, GY = 12, EDGE = 44;  // tiles, origin, grid size, platform thickness
const iso = (x, y) => [(x - y) * TW / 2 + OX, (x + y) * TH / 2 + OY];

const ROLES = [
  { match: /-research-\d+$/, role: "Researcher", color: "#38bdf8", desk: [0.8, 0.8] },
  { match: /-topic_qa-\d+$/, role: "Fact checker", color: "#a78bfa", desk: [3.8, 0.8] },
  { match: /-start_production-\d+$/, role: "Producer", color: "#f472b6", desk: [0.8, 3.0] },
  { match: /-script-storyboard/, role: "Studio crew", color: "#f2b33d", desk: [9.4, 7.4] },
  { match: /-assets-\d+$/, role: "Art director", color: "#34d399", desk: [0.8, 7.2] },
  { match: /-animate-\d+$/, role: "Animator", color: "#fb923c", desk: [3.8, 7.2] },
  { match: /-playback_check-\d+$/, role: "Projectionist", color: "#60a5fa", desk: [0.8, 9.6] },
  { match: /-schedule-publish-verify-\d+$/, role: "Publisher", color: "#e879f9", desk: [3.8, 9.6] },
  { match: /-analytics-portfolio-\d+$/, role: "Analyst", color: "#facc15", desk: [9.4, 9.9] },
  { match: /archiver/, role: "Archivist", color: "#94a3b8", desk: [3.8, 3.0] },
];
const BEDS = [[9.6, 0.6], [11.2, 0.6], [12.8, 0.6], [14.4, 0.6], [9.6, 2.2], [11.2, 2.2], [12.8, 2.2], [14.4, 2.2], [12.8, 3.6], [14.4, 3.6]];
const REPAIR = [[9.8, 3.9], [11.0, 3.9], [9.8, 4.6], [11.0, 4.6]];
const PIT = [11.2, 8.0, 14.6, 10.4];                       // the glowing "render core" in the studio quadrant
const PATH = (x, y) => (y >= 5 && y < 7) || (x >= 7 && x < 9);   // teal corridors between departments
const COLUMNS = [[6.4, 4.4], [9.1, 4.4], [6.4, 7.1], [9.1, 7.1], [0.2, 11.2], [15.2, 11.2], [15.2, 4.6]];
const PROPS = [["pot", 6.2, 0.4], ["barrel", 0.3, 5.8], ["pot", 15.3, 6.0], ["crate", 9.6, 10.9], ["pot", 6.3, 11.1], ["barrel", 15.2, 7.4], ["plant", 2.6, 5.9], ["plant", 12.6, 5.9]];
const JOB = {
  research: "researching", topic_qa: "checking topics", start_production: "starting a video", script: "writing a script",
  storyboard: "storyboarding", tts: "recording narration", subtitles: "timing subtitles", render: "editing video",
  video_qa: "checking the video", metadata: "writing titles", assets: "finding footage", animate: "animating",
  playback_check: "test-playing", schedule: "scheduling", publish: "uploading", verify: "verifying", analytics: "reading analytics", portfolio: "reviewing channels",
};

export function mood(w) {
  if (w.state === "down") return { mood: "broken", face: "🔧", say: "not checking in" };
  if (w.state === "working") {
    if ((w.queued || 0) > 10) return { mood: "stressed", face: "😅", say: `${w.queued} jobs waiting` };
    if ((w.job_seconds || 0) > 240) return { mood: "intense", face: "😤", say: "long job" };
    return { mood: "focused", face: "😐", say: JOB[w.job_kind] || w.job_kind };
  }
  if (w.last_status === "done" && w.last_ago_s != null && w.last_ago_s < 60) return { mood: "happy", face: "😄", say: "just finished" };
  if ((w.last_status === "dead" || w.last_status === "failed") && w.last_ago_s != null && w.last_ago_s < 900) return { mood: "upset", face: "😠", say: "a job failed" };
  return { mood: "sleepy", face: "😴", say: "napping" };
}

function Box({ x, y, w = 1.6, d = 1, h = 22, top, side, front }) {
  const [ax, ay] = iso(x, y), [bx, by] = iso(x + w, y), [cx, cy] = iso(x + w, y + d), [dx, dy] = iso(x, y + d);
  return (
    <g>
      <polygon points={`${dx},${dy} ${cx},${cy} ${cx},${cy + h} ${dx},${dy + h}`} fill={front} />
      <polygon points={`${bx},${by} ${cx},${cy} ${cx},${cy + h} ${bx},${by + h}`} fill={side} />
      <polygon points={`${ax},${ay} ${bx},${by} ${cx},${cy} ${dx},${dy}`} fill={top} />
    </g>
  );
}

function Column({ x, y }) {
  const [cx, cy] = iso(x, y);
  return (
    <g transform={`translate(${cx},${cy})`}>
      <ellipse cx="0" cy="4" rx="22" ry="9" fill="rgba(40,20,50,.45)" />
      <rect x="-16" y="-78" width="32" height="80" fill="#c97b4a" />
      <rect x="-16" y="-78" width="8" height="80" fill="#e09a63" />
      <rect x="-16" y="-50" width="32" height="12" fill="#2f8f8b" /><rect x="-16" y="-38" width="32" height="5" fill="#d9483b" />
      <path d="M-16,-56 q4,-5 8,0 t8,0 t8,0 t8,0" stroke="#3aa3a0" strokeWidth="3" fill="none" />
      <ellipse cx="0" cy="2" rx="16" ry="6" fill="#a3603a" />
      <ellipse cx="0" cy="-78" rx="16" ry="6" fill="#4a2a44" stroke="#e09a63" strokeWidth="2" />
    </g>
  );
}

function Prop({ kind, x, y }) {
  const [cx, cy] = iso(x, y);
  if (kind === "barrel") return (
    <g transform={`translate(${cx},${cy})`}><ellipse cx="0" cy="3" rx="16" ry="6" fill="rgba(40,20,50,.4)" />
      <rect x="-13" y="-24" width="26" height="26" rx="4" fill="#b8733f" /><rect x="-13" y="-17" width="26" height="3" fill="#7c4a24" />
      <rect x="-13" y="-7" width="26" height="3" fill="#7c4a24" /><ellipse cx="0" cy="-24" rx="13" ry="5" fill="#d08a50" stroke="#7c4a24" strokeWidth="1.5" /></g>);
  if (kind === "crate") return <Box x={x - 0.4} y={y - 0.4} w={0.8} d={0.8} h={20} top="#d9a066" side="#9a5c2e" front="#b8733f" />;
  if (kind === "plant") return (
    <g transform={`translate(${cx},${cy})`}><ellipse cx="0" cy="3" rx="12" ry="5" fill="rgba(40,20,50,.4)" />
      <path d="M-9,-12 h18 l-3,14 h-12z" fill="#c97b4a" /><circle cx="-6" cy="-20" r="8" fill="#3f9f5a" /><circle cx="5" cy="-24" r="9" fill="#4fb46a" /><circle cx="0" cy="-32" r="7" fill="#5cc477" /></g>);
  return (
    <g transform={`translate(${cx},${cy})`}><ellipse cx="0" cy="3" rx="13" ry="5" fill="rgba(40,20,50,.4)" />
      <path d="M-12,-8 q0,-14 12,-14 q12,0 12,14 q0,10 -12,10 q-12,0 -12,-10z" fill="#e3a43a" /><rect x="-5" y="-28" width="10" height="7" fill="#c98a24" />
      <ellipse cx="0" cy="-28" rx="6" ry="2.5" fill="#7a4a12" /><path d="M-8,-12 q8,4 16,0" stroke="#fde68a" strokeWidth="2" fill="none" /></g>);
}

function Face({ m }) {
  const eyes = {
    focused: <><rect x="-9" y="-3" width="6" height="3" rx="1" /><rect x="3" y="-3" width="6" height="3" rx="1" /></>,
    intense: <><path d="M-10,-6 l7,2 M10,-6 l-7,2" stroke="#7dd3fc" strokeWidth="2" /><circle cx="-6" cy="-1" r="2" /><circle cx="6" cy="-1" r="2" /></>,
    stressed: <><circle cx="-6" cy="-2" r="3" /><circle cx="6" cy="-2" r="3" /></>,
    happy: <><path d="M-10,-1 q4,-6 8,0 M2,-1 q4,-6 8,0" stroke="#7dd3fc" strokeWidth="2.4" fill="none" /></>,
    upset: <><path d="M-10,-7 l7,3 M10,-7 l-7,3" stroke="#fca5a5" strokeWidth="2.4" /><circle cx="-6" cy="-1" r="2" /><circle cx="6" cy="-1" r="2" /></>,
    sleepy: <><path d="M-10,-1 h7 M3,-1 h7" stroke="#7dd3fc" strokeWidth="2.2" /></>,
    broken: <><path d="M-9,-5 l6,6 M-3,-5 l-6,6 M3,-5 l6,6 M9,-5 l-6,6" stroke="#fca5a5" strokeWidth="2" /></>,
  }[m];
  const mouth = {
    focused: <path d="M-5,6 h10" stroke="#7dd3fc" strokeWidth="2" />, intense: <path d="M-5,7 h10" stroke="#7dd3fc" strokeWidth="2.4" />,
    stressed: <path d="M-6,7 q3,-3 6,0 q3,3 6,0" stroke="#7dd3fc" strokeWidth="2" fill="none" />,
    happy: <path d="M-6,4 q6,7 12,0" stroke="#7dd3fc" strokeWidth="2.4" fill="none" />,
    upset: <path d="M-6,8 q6,-6 12,0" stroke="#fca5a5" strokeWidth="2.4" fill="none" />,
    sleepy: <circle cx="0" cy="6" r="2" fill="none" stroke="#7dd3fc" strokeWidth="1.6" />,
    broken: <path d="M-6,7 l3,-2 l3,2 l3,-2 l3,2" stroke="#fca5a5" strokeWidth="1.8" fill="none" />,
  }[m];
  return <g fill="#7dd3fc">{eyes}{mouth}</g>;
}

function Bot({ b }) {
  const [x, y] = iso(...b.spot);
  return (
    <g className={`bot2 m-${b.mood}`} style={{ transform: `translate(${x}px, ${y - 6}px)` }}>
      <title>{`${b.role}: ${b.say}${b.job_target ? ` (${b.job_target})` : ""}`}</title>
      <ellipse cx="0" cy="2" rx="16" ry="6" fill="rgba(0,0,0,.35)" />
      <g className="sprite">
        <rect className="arm l" x="-20" y="-30" width="6" height="16" rx="3" fill={b.color} />
        <rect className="arm r" x="14" y="-30" width="6" height="16" rx="3" fill={b.color} />
        <rect x="-14" y="-34" width="28" height="30" rx="8" fill={b.color} />
        <rect x="-8" y="-6" width="5" height="8" rx="2" fill={b.color} /><rect x="3" y="-6" width="5" height="8" rx="2" fill={b.color} />
        <rect x="-17" y="-66" width="34" height="30" rx="10" fill={b.color} />
        <rect x="-13" y="-62" width="26" height="22" rx="6" fill={b.mood === "upset" ? "#450a0a" : "#0f172a"} />
        <g transform="translate(0,-51)"><Face m={b.mood} /></g>
        <line x1="0" y1="-66" x2="0" y2="-76" stroke={b.color} strokeWidth="2" />
        <circle className="led" cx="0" cy="-78" r="3" fill={b.mood === "broken" ? "#ef4444" : "#a3e635"} />
        {b.mood === "stressed" && <path className="sweat" d="M18,-62 q3,5 0,8 q-3,-3 0,-8z" fill="#7dd3fc" />}
        {b.mood === "upset" && <g className="steam" fill="#cbd5e1" opacity=".8"><circle cx="-12" cy="-78" r="4" /><circle cx="12" cy="-80" r="3" /></g>}
        {b.mood === "broken" && <g className="spark" stroke="#facc15" strokeWidth="2"><path d="M20,-70 l6,-6 M22,-60 l8,0 M20,-50 l6,6" /></g>}
        {b.mood === "happy" && <g className="stars" fill="#fde047"><path d="M-24,-74 l2,5 5,0 -4,3 2,5 -5,-3 -5,3 2,-5 -4,-3 5,0z" /><path d="M22,-82 l1.5,4 4,0 -3,2.4 1.5,4 -4,-2.4 -4,2.4 1.5,-4 -3,-2.4 4,0z" /></g>}
      </g>
      {b.mood === "sleepy" ? (
        <text className="zzz2" x="14" y="-34" fill="#e9d5ff" fontSize="13" fontWeight="800">z z</text>
      ) : (
        <g className="bubble" transform="translate(22,-96)">
          <rect x="-4" y="-18" width="30" height="24" rx="10" fill="#f8fafc" />
          <text x="11" y="0" textAnchor="middle" fontSize="15">{b.face}</text>
        </g>
      )}
    </g>
  );
}

export default function Office() {
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);
  useEffect(() => {
    let alive = true;
    const load = () => fetch("/api/workers").then((r) => r.json())
      .then((d) => { if (alive) { if (d.error) setError(d.error); else { setData(d); setError(null); } } })
      .catch((e) => alive && setError(e.message));
    load();
    const t = setInterval(load, 4000);
    return () => { alive = false; clearInterval(t); };
  }, []);

  let bed = 0, fix = 0;
  const bots = (data?.workers || []).map((w) => {
    const r = ROLES.find((x) => x.match.test(w.name));
    if (!r) return null;
    const m = mood(w);
    const spot = m.mood === "broken" ? REPAIR[fix++ % REPAIR.length]
      : w.state === "working" || m.mood === "happy" || m.mood === "upset" ? [r.desk[0] + 0.8, r.desk[1] + 1.25]
      : (([bx, by]) => [bx + 0.65, by + 0.5])(BEDS[bed++ % BEDS.length]);
    return { ...w, ...r, ...m, spot };
  }).filter(Boolean).sort((a, b) => (a.spot[0] + a.spot[1]) - (b.spot[0] + b.spot[1]));

  const poly = (pts) => pts.map((q) => q.join(",")).join(" ");
  const floor = [];
  for (let gx = 0; gx < GX; gx++) for (let gy = 0; gy < GY; gy++) {
    const teal = PATH(gx, gy), seed = (gx * 37 + gy * 91) % 7;
    const [px, py] = iso(gx + 0.5, gy + 0.5);
    floor.push(
      <g key={`${gx}-${gy}`}>
        <polygon points={poly([iso(gx, gy), iso(gx + 1, gy), iso(gx + 1, gy + 1), iso(gx, gy + 1)])}
          fill={teal ? (seed % 2 ? "#3aa3a0" : "#359893") : (seed % 3 ? "#e0aa70" : "#d79d62")} stroke={teal ? "#2b6fd6" : "#b9824e"} strokeWidth="1" />
        {!teal && seed < 3 && <circle cx={px + (seed - 1) * 9} cy={py - 2} r="1.4" fill="#f6d27a" />}
        {!teal && seed === 5 && <path d={`M${px - 10},${py} l6,-3 l5,2`} stroke="#b9824e" strokeWidth="1" fill="none" />}
        {teal && seed === 4 && <path d={`M${px - 4},${py + 2} l2,-5 l2,5`} stroke="#5fd68a" strokeWidth="1" fill="none" />}
      </g>);
  }
  const [p0, p1, p2, p3] = [iso(PIT[0], PIT[1]), iso(PIT[2], PIT[1]), iso(PIT[2], PIT[3]), iso(PIT[0], PIT[3])];
  const zig = (a, b, n = 10) => Array.from({ length: n + 1 }, (_, i) => {
    const t = i / n; return `${a[0] + (b[0] - a[0]) * t},${a[1] + (b[1] - a[1]) * t + (i % 2 ? 7 : 0) + 4}`; }).join(" ");
  const zone = (x0, y0, x1, y1) => [iso(x0, y0), iso(x1, y0), iso(x1, y1), iso(x0, y1)].map((q) => q.join(",")).join(" ");
  const working = bots.filter((b) => ["focused", "intense", "stressed"].includes(b.mood)).length;

  return (
    <section>
      {error && <p className="error">Can't reach the workers right now: {error}</p>}
      <p className="note">{data ? `${working} of ${bots.length} bots working · ${data.jobs.queued || 0} jobs waiting · ${data.jobs.dead || 0} need a human` : "Loading…"}</p>
      <div className="floor2">
        <svg viewBox="0 0 1000 600" role="img" aria-label={`Isometric office: ${working} bots working`}>
          <defs>
            <radialGradient id="core" cx="50%" cy="55%" r="60%"><stop offset="0" stopColor="#fff3a3" /><stop offset=".45" stopColor="#ffd23f" /><stop offset="1" stopColor="#ff8a1f" /></radialGradient>
          </defs>
          {/* floating platform edges */}
          <polygon points={poly([iso(0, GY), iso(GX, GY), [iso(GX, GY)[0], iso(GX, GY)[1] + EDGE], [iso(0, GY)[0], iso(0, GY)[1] + EDGE]])} fill="#7a3e6b" />
          <polygon points={poly([iso(GX, 0), iso(GX, GY), [iso(GX, GY)[0], iso(GX, GY)[1] + EDGE], [iso(GX, 0)[0], iso(GX, 0)[1] + EDGE]])} fill="#5a2c55" />
          {floor}
          {/* lounge rug and repair hazard pad */}
          <polygon points={zone(9.3, 0.3, 15.8, 3.4)} fill="rgba(124,58,237,.28)" stroke="#a78bfa" strokeWidth="2" />
          <polygon points={zone(9.4, 3.6, 11.9, 5.0)} fill="rgba(232,106,95,.25)" stroke="#e86a5f" strokeWidth="2" strokeDasharray="8 5" />
          {/* glowing render core pit with zigzag rim */}
          <polygon points={poly([p0, p1, p2, p3])} fill="url(#core)" className="core" />
          <polygon points={poly([p0, p1, [p1[0], p1[1] + 14], [p0[0], p0[1] + 14]])} fill="#e4572e" opacity=".9" />
          <polygon points={poly([p3, p0, [p0[0], p0[1] + 14], [p3[0], p3[1] + 14]])} fill="#c2410c" opacity=".9" />
          <polyline points={zig(p0, p1)} stroke="#7c2d12" strokeWidth="2" fill="none" /><polyline points={zig(p3, p0)} stroke="#7c2d12" strokeWidth="2" fill="none" />
          {BEDS.map(([x, y], i) => (
            <g key={`b${i}`}><Box x={x} y={y} w={1.3} d={1.0} h={10} top="#f1e4d0" side="#8b5e3c" front="#a8754b" />
              <Box x={x} y={y} w={0.35} d={1.0} h={14} top="#c4b5fd" side="#7c3aed" front="#8b5cf6" /></g>))}
          {ROLES.map((r) => {
            const busy = bots.some((b) => b.role === r.role && ["focused", "intense", "stressed"].includes(b.mood));
            const [mx, my] = iso(r.desk[0] + 0.8, r.desk[1] + 0.2);
            return (
              <g key={r.role}>
                <Box x={r.desk[0]} y={r.desk[1]} top="#b97a45" side="#6e4222" front="#8a552c" />
                <rect x={mx - 16} y={my - 38} width="32" height="22" rx="3" fill={busy ? r.color : "#0f172a"} opacity={busy ? 0.9 : 1} stroke="#64748b" className={busy ? "screen on" : "screen"} />
              </g>
            );
          })}
          {[...COLUMNS.map(([x, y]) => ({ d: x + y, el: <Column key={`c${x}-${y}`} x={x} y={y} /> })),
            ...PROPS.map(([k, x, y]) => ({ d: x + y, el: <Prop key={`p${k}${x}-${y}`} kind={k} x={x} y={y} /> })),
            ...bots.map((b) => ({ d: b.spot[0] + b.spot[1] + 0.01, el: <Bot key={b.name} b={b} /> }))]
            .sort((a, b) => a.d - b.d).map((o) => o.el)}
          <text x={iso((PIT[0] + PIT[2]) / 2, (PIT[1] + PIT[3]) / 2)[0]} y={iso((PIT[0] + PIT[2]) / 2, (PIT[1] + PIT[3]) / 2)[1] + 30} className="corelabel">Render core</text>
          <text x={iso(10.6, 3.6)[0]} y={iso(10.6, 3.6)[1] + 34} className="zlabel">Repair bay</text>
          <text x={iso(12.6, 0.3)[0]} y={iso(12.6, 0.3)[1] - 6} className="zlabel">Lounge</text>
          {ROLES.map((r) => {
            const [lx, ly] = iso(r.desk[0] + 0.8, r.desk[1] + 1);
            const w = r.role.length * 7 + 16;
            return (
              <g key={`l${r.role}`} transform={`translate(${lx},${ly + 26})`}>
                <rect x={-w / 2} y="-12" width={w} height="18" rx="6" fill="#2a1a3e" opacity=".85" />
                <text x="0" y="1" className="dlabel">{r.role}</text>
              </g>
            );
          })}
        </svg>
      </div>
      <ul className="legend">
        {bots.map((b) => <li key={b.name}><span className="dot" style={{ background: b.color }} />{b.face} {b.role}: {b.say}{b.job_target ? ` · ${b.job_target}` : ""}</li>)}
      </ul>
    </section>
  );
}
