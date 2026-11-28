"use client";
import { useEffect, useState } from "react";

// 2.5D isometric office. Every bot is a real worker; its place and mood come from live signals (no AI tokens).
const TW = 60, TH = 30, OX = 470, OY = 70, EDGE = 40;   // tile size, origin, island thickness
const iso = (x, y) => [(x - y) * TW / 2 + OX, (x + y) * TH / 2 + OY];

// Islands [x0, y0, x1, y1, name]: a central plaza around the render core and four wings, like a game lobby.
const ISLANDS = [
  [6, 0, 12, 3.4, "Research lab"],
  [0, 5, 4.4, 9, "Studio"],
  [6, 5, 12, 9, "Plaza"],
  [13.6, 5, 18, 9, "Lounge"],
  [6, 10.6, 12, 14, "Broadcast"],
  [13.6, 10.6, 16.6, 13, "Repair bay"],
];
// Teal bridges between islands [x0, y0, x1, y1]
const BRIDGES = [[8.4, 3.4, 9.6, 5], [4.4, 6.4, 6, 7.6], [12, 6.4, 13.6, 7.6], [8.4, 9, 9.6, 10.6], [14.6, 9, 15.6, 10.6]];

const ROLES = [
  { match: /-research-\d+$/, role: "Researcher", color: "#38bdf8", desk: [6.4, 0.4] },
  { match: /-topic_qa-\d+$/, role: "Fact checker", color: "#a78bfa", desk: [8.3, 0.4] },
  { match: /-start_production-\d+$/, role: "Producer", color: "#f472b6", desk: [10.2, 0.4] },
  { match: /-script-storyboard/, role: "Studio crew", color: "#f2b33d", desk: [0.4, 5.4] },
  { match: /-assets-\d+$/, role: "Art director", color: "#34d399", desk: [2.5, 5.4] },
  { match: /-animate-\d+$/, role: "Animator", color: "#fb923c", desk: [0.4, 7.2] },
  { match: /-playback_check-\d+$/, role: "Projectionist", color: "#60a5fa", desk: [6.3, 11.0] },
  { match: /-schedule-publish-verify-\d+$/, role: "Publisher", color: "#e879f9", desk: [7.8, 11.0] },
  { match: /-analytics-portfolio-\d+$/, role: "Analyst", color: "#facc15", desk: [9.3, 11.0] },
  { match: /archiver/, role: "Archivist", color: "#94a3b8", desk: [10.8, 11.0] },
];
const DESK_W = 1.3;
const BEDS = [[14.0, 5.3], [15.9, 5.3], [14.0, 6.3], [15.9, 6.3], [14.0, 7.3], [15.9, 7.3], [14.0, 8.2], [15.9, 8.2], [2.6, 7.3], [6.4, 8.3]];
const REPAIR = [[14.4, 11.4], [15.6, 11.4], [14.4, 12.3], [15.6, 12.3]];
const PIT = [7.6, 5.8, 10.4, 8.2];                       // the glowing render core in the middle of the plaza
const COLUMNS = [[6.3, 5.3], [11.7, 5.3], [6.3, 8.7], [11.7, 8.7], [6.3, 0.3], [11.7, 0.3]];
const PROPS = [["plant", 3.9, 5.3], ["barrel", 3.9, 8.6], ["pot", 17.6, 5.3], ["crate", 11.6, 13.6], ["pot", 6.4, 13.6],
               ["barrel", 17.6, 8.6], ["plant", 11.6, 3.0], ["pot", 16.2, 12.6]];
const DREAM_ICON = {
  research: "🔎", topic_qa: "✅", start_production: "🎬", script: "📜", storyboard: "🗂️", tts: "🎙️", subtitles: "💬",
  assets: "🖼️", animate: "✨", render: "🎞️", video_qa: "🔍", metadata: "🏷️", playback_check: "📺", schedule: "📅",
  publish: "🚀", verify: "☑️", analytics: "📈", portfolio: "📊", watchdog: "🛡️", report: "📰",
};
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
        <g className="dream">
          <text className="zzz2" x="14" y="-34" fill="#e9d5ff" fontSize="13" fontWeight="800">z z</text>
          {b.dream && (
            <g transform="translate(-6,-58)">
              <circle cx="10" cy="10" r="2.5" fill="#f5f3ff" opacity=".8" /><circle cx="16" cy="2" r="4" fill="#f5f3ff" opacity=".85" />
              <g transform="translate(6,-30)">
                <path d="M8,22 q-10,0 -9,-9 q1,-9 11,-8 q4,-7 13,-4 q9,-4 14,4 q11,0 10,9 q-1,8 -10,8 z" fill="#f5f3ff" />
                <text x="23" y="16" textAnchor="middle" fontSize="11" fontWeight="700" fill="#4c1d95">{b.dream}</text>
              </g>
            </g>
          )}
        </g>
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
      : w.state === "working" || m.mood === "happy" || m.mood === "upset" ? [r.desk[0] + DESK_W / 2, r.desk[1] + 1.25]
      : (([bx, by]) => [bx + 0.65, by + 0.5])(BEDS[bed++ % BEDS.length]);
    const short = (t) => (t || "").replace(/^P-\d{4}-\d{2}-/, "P-");
    const dream = w.done_kind ? `${DREAM_ICON[w.done_kind] || "⭐"} ${short(w.done_target) || ""}`.trim() : (r.role === "Archivist" ? "📦 archived" : null);
    return { ...w, ...r, ...m, spot, dream };
  }).filter(Boolean).sort((a, b) => (a.spot[0] + a.spot[1]) - (b.spot[0] + b.spot[1]));

  const poly = (pts) => pts.map((q) => q.join(",")).join(" ");
  const quad = (x0, y0, x1, y1) => poly([iso(x0, y0), iso(x1, y0), iso(x1, y1), iso(x0, y1)]);
  const [p0, p1, p2, p3] = [iso(PIT[0], PIT[1]), iso(PIT[2], PIT[1]), iso(PIT[2], PIT[3]), iso(PIT[0], PIT[3])];
  const zig = (a, b, n = 10) => Array.from({ length: n + 1 }, (_, i) => {
    const t = i / n; return `${a[0] + (b[0] - a[0]) * t},${a[1] + (b[1] - a[1]) * t + (i % 2 ? 7 : 0) + 4}`; }).join(" ");
  const islandsByDepth = [...ISLANDS].sort((a, b) => (a[0] + a[1]) - (b[0] + b[1]));
  const island = ([x0, y0, x1, y1, name]) => {
    const tiles = [];
    for (let gx = Math.floor(x0); gx < x1; gx++) for (let gy = Math.floor(y0); gy < y1; gy++) {
      const ax = Math.max(gx, x0), ay = Math.max(gy, y0), bx = Math.min(gx + 1, x1), by = Math.min(gy + 1, y1);
      const seed = (gx * 37 + gy * 91) % 7, [px, py] = iso((ax + bx) / 2, (ay + by) / 2);
      tiles.push(<polygon key={`${gx}-${gy}`} points={quad(ax, ay, bx, by)} fill={name === "Plaza" ? (seed % 2 ? "#3aa3a0" : "#359893") : (seed % 3 ? "#e0aa70" : "#d79d62")}
        stroke={name === "Plaza" ? "#2b6fd6" : "#b9824e"} strokeWidth="1" />);
      if (name !== "Plaza" && seed < 2) tiles.push(<circle key={`s${gx}-${gy}`} cx={px + (seed - 1) * 8} cy={py - 2} r="1.3" fill="#f6d27a" />);
    }
    const [a, b, c] = [iso(x0, y1), iso(x1, y1), iso(x1, y0)];
    return (
      <g key={name}>
        <polygon points={poly([a, b, [b[0], b[1] + EDGE], [a[0], a[1] + EDGE]])} fill="#7a3e6b" />
        <polygon points={poly([c, b, [b[0], b[1] + EDGE], [c[0], c[1] + EDGE]])} fill="#5a2c55" />
        {tiles}
        {name === "Lounge" && <polygon points={quad(x0 + 0.2, y0 + 0.2, x1 - 0.2, y1 - 0.2)} fill="rgba(124,58,237,.28)" stroke="#a78bfa" strokeWidth="2" />}
        {name === "Repair bay" && <polygon points={quad(x0 + 0.2, y0 + 0.2, x1 - 0.2, y1 - 0.2)} fill="rgba(232,106,95,.25)" stroke="#e86a5f" strokeWidth="2" strokeDasharray="8 5" />}
      </g>
    );
  };
  const working = bots.filter((b) => ["focused", "intense", "stressed"].includes(b.mood)).length;

  return (
    <section>
      {error && <p className="error">Can't reach the workers right now: {error}</p>}
      <p className="note">{data ? `${working} of ${bots.length} bots working · ${data.jobs.queued || 0} jobs waiting · ${data.jobs.dead || 0} need a human` : "Loading…"}</p>
      <div className="floor2">
        <svg viewBox="0 0 1080 680" role="img" aria-label={`Isometric office: ${working} bots working`}>
          <defs>
            <radialGradient id="core" cx="50%" cy="55%" r="60%"><stop offset="0" stopColor="#fff3a3" /><stop offset=".45" stopColor="#ffd23f" /><stop offset="1" stopColor="#ff8a1f" /></radialGradient>
          </defs>
          {BRIDGES.map(([x0, y0, x1, y1], i) => (
            <g key={`br${i}`}>
              <polygon points={poly([iso(x0, y1), iso(x1, y1), [iso(x1, y1)[0], iso(x1, y1)[1] + 10], [iso(x0, y1)[0], iso(x0, y1)[1] + 10]])} fill="#2b6fd6" />
              <polygon points={quad(x0, y0, x1, y1)} fill="#3aa3a0" stroke="#2b6fd6" strokeWidth="1.5" />
            </g>
          ))}
          {islandsByDepth.map(island)}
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
            const [mx, my] = iso(r.desk[0] + DESK_W / 2, r.desk[1] + 0.2);
            return (
              <g key={r.role}>
                <Box x={r.desk[0]} y={r.desk[1]} w={DESK_W} top="#b97a45" side="#6e4222" front="#8a552c" />
                <rect x={mx - 16} y={my - 38} width="32" height="22" rx="3" fill={busy ? r.color : "#0f172a"} opacity={busy ? 0.9 : 1} stroke="#64748b" className={busy ? "screen on" : "screen"} />
              </g>
            );
          })}
          {[...COLUMNS.map(([x, y]) => ({ d: x + y, el: <Column key={`c${x}-${y}`} x={x} y={y} /> })),
            ...PROPS.map(([k, x, y]) => ({ d: x + y, el: <Prop key={`p${k}${x}-${y}`} kind={k} x={x} y={y} /> })),
            ...bots.map((b) => ({ d: b.spot[0] + b.spot[1] + 0.01, el: <Bot key={b.name} b={b} /> }))]
            .sort((a, b) => a.d - b.d).map((o) => o.el)}
          <text x={iso((PIT[0] + PIT[2]) / 2, (PIT[1] + PIT[3]) / 2)[0]} y={iso((PIT[0] + PIT[2]) / 2, (PIT[1] + PIT[3]) / 2)[1] + 30} className="corelabel">Render core</text>
          {ISLANDS.filter((i) => i[4] !== "Plaza").map(([x0, y0, x1, , name]) => (
            <text key={`z${name}`} x={iso((x0 + x1) / 2, y0)[0]} y={iso((x0 + x1) / 2, y0)[1] - 8} className="zlabel">{name}</text>
          ))}
          {ROLES.map((r) => {
            const [lx, ly] = iso(r.desk[0] + DESK_W / 2, r.desk[1] + 1);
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
