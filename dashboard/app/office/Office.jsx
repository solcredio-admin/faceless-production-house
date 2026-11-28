"use client";
import { useEffect, useState } from "react";

// 2.5D isometric office. Every bot is a real worker; its place and mood come from live signals (no AI tokens).
const TW = 72, TH = 36, OX = 520, OY = 70;              // tile size + origin of the isometric grid
const iso = (x, y) => [(x - y) * TW / 2 + OX, (x + y) * TH / 2 + OY];

const ROLES = [
  { match: /-research-\d+$/, role: "Researcher", color: "#38bdf8", desk: [1, 1] },
  { match: /-topic_qa-\d+$/, role: "Fact checker", color: "#a78bfa", desk: [1, 4] },
  { match: /-start_production-\d+$/, role: "Producer", color: "#f472b6", desk: [1, 7] },
  { match: /-script-storyboard/, role: "Studio crew", color: "#f2b33d", desk: [4, 1] },
  { match: /-assets-\d+$/, role: "Art director", color: "#34d399", desk: [4, 4] },
  { match: /-animate-\d+$/, role: "Animator", color: "#fb923c", desk: [4, 7] },
  { match: /-playback_check-\d+$/, role: "Projectionist", color: "#60a5fa", desk: [7, 1] },
  { match: /-schedule-publish-verify-\d+$/, role: "Publisher", color: "#e879f9", desk: [7, 4] },
  { match: /-analytics-portfolio-\d+$/, role: "Analyst", color: "#facc15", desk: [7, 7] },
  { match: /archiver/, role: "Archivist", color: "#94a3b8", desk: [10, 7] },
];
const BEDS = [[11, 0], [12.5, 0], [11, 1.6], [12.5, 1.6], [11, 3.2], [12.5, 3.2], [11, 4.8], [12.5, 4.8], [9.6, 1.6], [9.6, 3.2]];
const REPAIR = [[11.2, 8.2], [12.6, 8.2], [11.2, 9.4], [12.6, 9.4]];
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
      <g className="bubble" transform="translate(22,-96)">
        <rect x="-4" y="-18" width="30" height="24" rx="10" fill="#f8fafc" />
        <text x="11" y="0" textAnchor="middle" fontSize="15">{b.face}</text>
        {b.mood === "sleepy" && <text className="zzz2" x="34" y="-10" fill="#c4b5fd" fontSize="14" fontWeight="700">z z</text>}
      </g>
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
      : w.state === "working" || m.mood === "happy" || m.mood === "upset" ? [r.desk[0] + 0.8, r.desk[1] + 1.5]
      : BEDS[bed++ % BEDS.length];
    return { ...w, ...r, ...m, spot };
  }).filter(Boolean).sort((a, b) => (a.spot[0] + a.spot[1]) - (b.spot[0] + b.spot[1]));

  const floor = [];
  for (let gx = 0; gx < 14; gx++) for (let gy = 0; gy < 11; gy++) {
    const p = [iso(gx, gy), iso(gx + 1, gy), iso(gx + 1, gy + 1), iso(gx, gy + 1)].map((q) => q.join(",")).join(" ");
    floor.push(<polygon key={`${gx}-${gy}`} points={p} fill={(gx + gy) % 2 ? "#26323e" : "#2a3744"} stroke="#1e2833" strokeWidth="1" />);
  }
  const zone = (x0, y0, x1, y1) => [iso(x0, y0), iso(x1, y0), iso(x1, y1), iso(x0, y1)].map((q) => q.join(",")).join(" ");
  const working = bots.filter((b) => ["focused", "intense", "stressed"].includes(b.mood)).length;

  return (
    <section>
      {error && <p className="error">Can't reach the workers right now: {error}</p>}
      <p className="note">{data ? `${working} of ${bots.length} bots working · ${data.jobs.queued || 0} jobs waiting · ${data.jobs.dead || 0} need a human` : "Loading…"}</p>
      <div className="floor2">
        <svg viewBox="0 0 1100 640" role="img" aria-label={`Isometric office: ${working} bots working`}>
          {floor}
          <polygon points={zone(9.2, -0.4, 14, 6.2)} fill="rgba(124,58,237,.10)" stroke="#6d28d9" strokeDasharray="6 6" />
          <polygon points={zone(10.6, 7.6, 14, 10.6)} fill="rgba(232,106,95,.10)" stroke="#e86a5f" strokeDasharray="6 6" />
          <text x={iso(11.6, -0.4)[0]} y={iso(11.6, -0.4)[1] - 8} className="zlabel">Lounge</text>
          <text x={iso(12.3, 7.6)[0]} y={iso(12.3, 7.6)[1] - 8} className="zlabel">Repair bay</text>
          {BEDS.map(([x, y], i) => <Box key={`b${i}`} x={x} y={y} w={1.3} d={1.1} h={10} top="#64748b" side="#475569" front="#3f4b5b" />)}
          {ROLES.map((r) => {
            const busy = bots.some((b) => b.role === r.role && ["focused", "intense", "stressed"].includes(b.mood));
            const [mx, my] = iso(r.desk[0] + 0.8, r.desk[1] + 0.2);
            return (
              <g key={r.role}>
                <Box x={r.desk[0]} y={r.desk[1]} top="#55667a" side="#3c4a59" front="#465668" />
                <rect x={mx - 16} y={my - 38} width="32" height="22" rx="3" fill={busy ? r.color : "#0f172a"} opacity={busy ? 0.9 : 1} stroke="#64748b" className={busy ? "screen on" : "screen"} />
                <text x={iso(r.desk[0], r.desk[1] + 1)[0] - 10} y={iso(r.desk[0], r.desk[1] + 1)[1] + 38} className="dlabel">{r.role}</text>
              </g>
            );
          })}
          {bots.map((b) => <Bot key={b.name} b={b} />)}
        </svg>
      </div>
      <ul className="legend">
        {bots.map((b) => <li key={b.name}><span className="dot" style={{ background: b.color }} />{b.face} {b.role}: {b.say}{b.job_target ? ` · ${b.job_target}` : ""}</li>)}
      </ul>
    </section>
  );
}
