"use client";
import { useEffect, useRef, useState } from "react";

// 2.5D cutaway house: floors stacked and stepped back, rooms of different sizes, an observatory tower on top.
// Every bot maps to a real worker; its workroom and mood come from live signals (no AI tokens).
// Idle bots sleep in the house's quarters and dream about how much they already finished.
const TW = 66, TH = 26, OX = 150, OY = 400, LH = 84, SLAB = 22, D = 3.4;
const iso = (x, y) => [(x - y) * TW / 2 + OX, (x + y) * TH / 2 + OY];
const at = (x, y, h = 0) => { const [a, b] = iso(x, y); return [a, b - h]; };
const poly = (pts) => pts.map((q) => q.join(",")).join(" ");
const faceY = (yp, xa, xb, h0, h1) => poly([at(xa, yp, h0), at(xb, yp, h0), at(xb, yp, h1), at(xa, yp, h1)]);
const faceX = (xp, ya, yb, h0, h1) => poly([at(xp, ya, h0), at(xp, yb, h0), at(xp, yb, h1), at(xp, ya, h1)]);

// A block standing at height z: base (x, y), w along x, d along y, h pixels tall.
function Block({ x, y, w, d, h, z = 0, top, left, right, className }) {
  const A = at(x, y, z + h), B = at(x + w, y, z + h), C = at(x + w, y + d, z + h), Dd = at(x, y + d, z + h);
  return (
    <g className={className}>
      <polygon points={poly([at(x, y + d, z), at(x + w, y + d, z), C, Dd])} fill={left} />
      <polygon points={poly([at(x + w, y, z), at(x + w, y + d, z), C, B])} fill={right} />
      {top !== "none" && <polygon points={poly([A, B, C, Dd])} fill={top} />}
    </g>
  );
}
const WOOD = { top: "#b97a45", left: "#8a552c", right: "#6e4222" };
const DARK = { top: "#8a552c", left: "#6e4222", right: "#4a2a14" };
const STEEL = { top: "#a3a8b0", left: "#7b8088", right: "#5b6068" };
const RED = { top: "#c0362c", left: "#8a2a22", right: "#6e221c" };
const BOOKS = ["#b8466a", "#2b6f8a", "#c9a227", "#3f9f5a", "#7a4ab8", "#d9483b"];

// Rooms follow the production flow: research and writing downstairs, production and publishing above, leadership at the top.
const ROOMS = [
  { key: "library", role: "Researcher", match: /-research-\d+$/, color: "#38bdf8", level: 0, x: 0, w: 3.6, wall: "#d6e2ef", floor: "#a86f42", kind: "planks", window: true },
  { key: "study", role: "Fact checker", match: /-topic_qa-\d+$/, color: "#a78bfa", level: 0, x: 3.6, w: 2.6, wall: "#e6e0f0", floor: "#b67b4b", kind: "planks", lamp: true },
  { key: "writers", role: "Studio crew", match: /-script-storyboard/, color: "#f2b33d", level: 0, x: 6.2, w: 4.0, wall: "#cfe0d6", floor: "#b67b4b", kind: "planks", lamp: true },
  { key: "stairs", level: 0, x: 10.2, w: 2.4, wall: "#efe6d6", floor: "#b67b4b", kind: "planks", window: true },
  { key: "archive", role: "Archivist", match: /archiver/, color: "#94a3b8", level: 0, x: 12.6, w: 2.8, wall: "#c9cdd2", floor: "#8a8680", kind: "tiles", lamp: true },
  { key: "quarters", level: 0, x: 15.4, w: 4.8, wall: "#e9dcc7", floor: "#a86f42", kind: "planks", window: true },
  { key: "atelier", role: "Art director", match: /-assets-\d+$/, color: "#34d399", level: 1, x: 0, w: 3.0, wall: "#f3ead8", floor: "#d6b98c", kind: "planks", window: true },
  { key: "den", role: "Animator", match: /-animate-\d+$/, color: "#fb923c", level: 1, x: 3.0, w: 3.2, wall: "#ded3ee", floor: "#8a6aa8", kind: "carpet" },
  { key: "screening", role: "Projectionist", match: /-playback_check-\d+$/, color: "#60a5fa", level: 1, x: 6.2, w: 3.6, wall: "#2b3448", floor: "#7a2e3a", kind: "carpet" },
  { key: "workshop", level: 1, x: 9.8, w: 3.2, wall: "#d9b9a0", floor: "#7a726c", kind: "tiles" },
  { key: "post", role: "Publisher", match: /-schedule-publish-verify-\d+$/, color: "#e879f9", level: 1, x: 13.0, w: 3.8, wall: "#e9dcc7", floor: "#a86f42", kind: "planks", window: true },
  { key: "office", role: "Producer", match: /-start_production-\d+$/, color: "#f472b6", level: 2, x: 4.0, w: 3.4, wall: "#f2dcdc", floor: "#8a5a3a", kind: "planks", window: true },
  { key: "observatory", role: "Analyst", match: /-analytics-portfolio-\d+$/, color: "#facc15", level: 3, x: 6.6, w: 3.0, wall: "#1e2a5a", floor: "#5a4a6a", kind: "tiles" },
];
const ROLES = ROOMS.filter((r) => r.role);
const place = (r) => ({ x0: r.x, y0: -r.level * D, z: r.level * LH, k: r.w / D });
const rows = [0, 1, 2, 3].map((L) => { const rs = ROOMS.filter((r) => r.level === L); return { L, x0: Math.min(...rs.map((r) => r.x)), x1: Math.max(...rs.map((r) => r.x + r.w)) }; });

// Where a working bot walks inside its room (local tile coords at the 3.4-tile reference width).
const SPOTS = [[1.5, 1.05], [1.0, 2.25], [2.5, 2.45]];
const FIX = [[1.3, 1.6], [2.3, 1.7], [1.3, 2.6]];
const STAIR_ROOM = ROOMS.find((r) => r.key === "stairs");
function commuteRoute(room, bedIndex) {
  const [bedX, bedY] = REST_BEDS[bedIndex % REST_BEDS.length];
  const { x0, y0, z, k } = place(room), stairs = place(STAIR_ROOM);
  const stairX = stairs.x0 + 1.6 * stairs.k, stairY = stairs.y0 + 2.6;
  const route = [at(bedX, bedY), at(stairX, stairY)];
  for (let floor = 1; floor <= room.level; floor++) route.push(at(stairX, -floor * D + 2.6, floor * LH));
  route.push(at(x0 + SPOTS[0][0] * k, y0 + SPOTS[0][1], z));
  return route;
}
const QUARTERS = ROOMS.find((r) => r.key === "quarters");
const REST_BEDS = Array.from({ length: 12 }, (_, i) => {
  const col = i % 4, row = Math.floor(i / 4), { x0, k } = place(QUARTERS);
  return [x0 + (0.35 + col * 0.78) * k, 0.55 + row * 0.88];
});
const GARDEN = [20.5, -3.0, 27.3, 2.6];
const CAMPFIRE = [GARDEN[0] + 1.6, GARDEN[1] + 5.0];
const BUSY = ["focused", "intense", "stressed"];

const JOB = {
  research: "researching", topic_qa: "checking topics", start_production: "starting a video", script: "writing a script",
  storyboard: "storyboarding", tts: "recording narration", subtitles: "timing subtitles", render: "editing video",
  video_qa: "checking the video", metadata: "writing titles", assets: "finding footage", animate: "animating",
  playback_check: "test-playing", schedule: "scheduling", publish: "uploading", verify: "verifying", analytics: "reading analytics", portfolio: "reviewing channels",
};

export function mood(w) {
  if (w.state === "down") return { mood: "broken", face: "🔧", say: "not checking in" };
  if (w.state === "working") {
    if ((w.queued || 0) > 10) return { mood: "stressed", face: "😅", say: `${JOB[w.job_kind] || w.job_kind}, ${w.queued} jobs waiting` };
    if ((w.job_seconds || 0) > 240) return { mood: "intense", face: "😤", say: `${JOB[w.job_kind] || w.job_kind}, long job` };
    return { mood: "focused", face: "😐", say: JOB[w.job_kind] || w.job_kind };
  }
  if (w.last_status === "done" && w.last_ago_s != null && w.last_ago_s < 60) return { mood: "happy", face: "😄", say: "just finished a job" };
  if ((w.last_status === "dead" || w.last_status === "failed") && w.last_ago_s != null && w.last_ago_s < 900) return { mood: "upset", face: "😠", say: "a job failed" };
  return { mood: "sleepy", face: "😴", say: "sleeping in the quarters" };
}

// What a resting bot dreams about: the work it already did, so it can rest without guilt.
export function dreamOf(w) {
  if (w.done_today > 0) return `✅ ${w.done_today} today`;
  if (w.done_total > 0) return `⭐ ${w.done_total} done`;
  return null;
}

function Prop({ kind, x, y, z = 0 }) {
  const [cx, cy] = at(x, y, z);
  if (kind === "barrel") return (
    <g transform={`translate(${cx},${cy})`}><ellipse cx="0" cy="2" rx="13" ry="5" fill="rgba(20,10,10,.25)" />
      <rect x="-10" y="-20" width="20" height="21" rx="4" fill="#b8733f" /><rect x="-10" y="-14" width="20" height="3" fill="#7c4a24" />
      <rect x="-10" y="-6" width="20" height="3" fill="#7c4a24" /><ellipse cx="0" cy="-20" rx="10" ry="4" fill="#d08a50" stroke="#7c4a24" strokeWidth="1.5" /></g>);
  if (kind === "crate") return <Block x={x - 0.3} y={y - 0.3} w={0.6} d={0.6} h={18} z={z} top="#d9a066" left="#b8733f" right="#9a5c2e" />;
  if (kind === "plant") return (
    <g transform={`translate(${cx},${cy})`}><ellipse cx="0" cy="2" rx="10" ry="4" fill="rgba(20,10,10,.25)" />
      <path d="M-7,-10 h14 l-3,12 h-8z" fill="#c97b4a" /><circle cx="-5" cy="-17" r="6" fill="#3f9f5a" /><circle cx="4" cy="-20" r="7" fill="#4fb46a" /><circle cx="0" cy="-27" r="5" fill="#5cc477" /></g>);
  if (kind === "lantern") return (
    <g transform={`translate(${cx},${cy})`}><rect x="-1.5" y="-46" width="3" height="46" fill="#3b2a20" />
      <rect x="-6" y="-58" width="12" height="13" rx="3" fill="#ffd23f" className="core" /><path d="M-7,-58 h14 l-3,-4 h-8z" fill="#3b2a20" /></g>);
  return null;
}

function Tree({ x, y, s = 1 }) {
  const [cx, cy] = at(x, y);
  return (
    <g transform={`translate(${cx},${cy}) scale(${s})`}>
      <ellipse cx="0" cy="3" rx="30" ry="9" fill="rgba(0,0,0,.14)" />
      <path d="M-5,0 q2,-26 -9,-44 l9,-4 q7,18 9,48z" fill="#7a4a2a" />
      <circle cx="-19" cy="-56" r="21" fill="#2f8f5a" /><circle cx="9" cy="-66" r="25" fill="#3aa86a" /><circle cx="-3" cy="-86" r="19" fill="#4cc27d" />
    </g>
  );
}

function Face({ m }) {
  const ink = "#3b2a20", red = "#b91c1c";
  const eyes = {
    focused: <><rect x="-8" y="-3" width="5" height="2.5" rx="1" /><rect x="3" y="-3" width="5" height="2.5" rx="1" /></>,
    intense: <><path d="M-9,-6 l6,2 M9,-6 l-6,2" stroke={ink} strokeWidth="1.8" /><circle cx="-5" cy="-1" r="1.8" /><circle cx="5" cy="-1" r="1.8" /></>,
    stressed: <><circle cx="-5" cy="-2" r="2.6" fill="#fff" stroke={ink} /><circle cx="5" cy="-2" r="2.6" fill="#fff" stroke={ink} /></>,
    happy: <path d="M-9,-1 q3.5,-5 7,0 M2,-1 q3.5,-5 7,0" stroke={ink} strokeWidth="2" fill="none" />,
    upset: <><path d="M-9,-7 l6,3 M9,-7 l-6,3" stroke={red} strokeWidth="2" /><circle cx="-5" cy="-1" r="1.8" /><circle cx="5" cy="-1" r="1.8" /></>,
    sleepy: <path d="M-9,-1 q3,2 6,0 M3,-1 q3,2 6,0" stroke={ink} strokeWidth="1.8" fill="none" />,
    broken: <path d="M-8,-5 l5,5 M-3,-5 l-5,5 M3,-5 l5,5 M8,-5 l-5,5" stroke={red} strokeWidth="1.8" />,
  }[m];
  const mouth = {
    focused: <path d="M-3,5 h6" stroke={ink} strokeWidth="1.6" />, intense: <path d="M-4,6 h8" stroke={ink} strokeWidth="2" />,
    stressed: <path d="M-5,6 q2.5,-2.5 5,0 q2.5,2.5 5,0" stroke={ink} strokeWidth="1.6" fill="none" />,
    happy: <path d="M-5,3 q5,6 10,0" stroke={ink} strokeWidth="2" fill="#e8798a" />,
    upset: <path d="M-5,7 q5,-5 10,0" stroke={red} strokeWidth="2" fill="none" />,
    sleepy: <ellipse cx="0" cy="5" rx="1.8" ry="2.2" fill="none" stroke={ink} strokeWidth="1.4" />,
    broken: <path d="M-5,6 l2.5,-2 l2.5,2 l2.5,-2 l2.5,2" stroke={red} strokeWidth="1.6" fill="none" />,
  }[m];
  return <g fill={ink}>{eyes}{mouth}</g>;
}

// A little hatted house helper: robe and hat in the role colour, a bell on the hat that blinks red when broken.
function Bot({ b, onHover }) {
  const [x, y] = b.position || at(b.spot[0], b.spot[1], b.z);
  return (
    <g className={`bot2 m-${b.mood}${b.walking ? " walking" : ""}${b.inTransit ? " in-transit" : ""}${b.interacting ? " interacting" : ""}`} style={{ transform: `translate(${x}px, ${y}px)` }} tabIndex={0} role="img"
       aria-label={`${b.role}: ${b.interacting ? "greeting another worker" : b.say}${b.job_target ? ` (${b.job_target})` : ""}`}
       onMouseEnter={() => onHover(b.name)} onMouseLeave={() => onHover(null)} onFocus={() => onHover(b.name)} onBlur={() => onHover(null)}>
      <rect x="-16" y="-66" width="32" height="70" fill="transparent" />
      <ellipse cx="0" cy="1" rx="11" ry="4" fill="rgba(20,10,10,.25)" />
      <g transform={`scale(${b.flip ? -0.82 : 0.82},0.82)`}>
        <g className="sprite">
          <rect className="leg l" x="-7" y="-7" width="5" height="8" rx="2" fill="#3b2a20" /><rect className="leg r" x="2" y="-7" width="5" height="8" rx="2" fill="#3b2a20" />
          <g className="arm l"><rect x="-17" y="-24" width="6" height="13" rx="3" fill={b.color} /><circle cx="-14" cy="-10" r="3" fill="#f3dcc0" /></g>
          <g className="arm r"><rect x="11" y="-24" width="6" height="13" rx="3" fill={b.color} /><circle cx="14" cy="-10" r="3" fill="#f3dcc0" /></g>
          <path d="M-13,-4 Q-12,-24 0,-27 Q12,-24 13,-4 Z" fill={b.color} />
          <path d="M0,-27 Q12,-24 13,-4 L3,-4 Q4,-18 0,-27 Z" fill="rgba(0,0,0,.18)" />
          <rect x="-12" y="-13" width="24" height="3" fill="rgba(60,30,20,.45)" />
          <circle cx="0" cy="-36" r="11" fill="#f3dcc0" />
          <circle cx="-7" cy="-32" r="2.2" fill="#f2a5a5" opacity=".7" /><circle cx="7" cy="-32" r="2.2" fill="#f2a5a5" opacity=".7" />
          <g transform="translate(0,-36) scale(.8)"><Face m={b.mood} /></g>
          <ellipse cx="0" cy="-43" rx="14" ry="4" fill={b.color} style={{ filter: "brightness(.72)" }} />
          <path d="M-10,-44 Q-2,-58 3,-70 Q6,-60 10,-44 Z" fill={b.color} style={{ filter: "brightness(.85)" }} />
          <circle className="led" cx="3" cy="-71" r="3" fill={b.mood === "broken" ? "#ef4444" : "#fde047"} />
          {b.mood === "stressed" && <path className="sweat" d="M13,-44 q3,5 0,8 q-3,-3 0,-8z" fill="#7dd3fc" />}
          {b.mood === "upset" && <g className="steam" fill="#cbd5e1" opacity=".8"><circle cx="-14" cy="-50" r="4" /><circle cx="14" cy="-52" r="3" /></g>}
          {b.mood === "broken" && <g className="spark" stroke="#facc15" strokeWidth="2"><path d="M16,-40 l6,-6 M18,-30 l8,0 M16,-20 l6,6" /></g>}
          {b.mood === "happy" && <g className="stars" fill="#fde047"><path d="M-22,-56 l2,5 5,0 -4,3 2,5 -5,-3 -5,3 2,-5 -4,-3 5,0z" /><path d="M18,-62 l1.5,4 4,0 -3,2.4 1.5,4 -4,-2.4 -4,2.4 1.5,-4 -3,-2.4 4,0z" /></g>}
        </g>
      </g>
      {b.mood === "sleepy" && !b.interacting ? (
        <g className="dream">
          <text className="zzz2" x="10" y="-22" fill="#7c3aed" fontSize="11" fontWeight="800">z z</text>
          {b.dream && (
            <g transform={`translate(-10,${-40 - b.lift})`}>
              <circle cx="10" cy="10" r="2" fill="#f5f3ff" stroke="#ddd6fe" /><circle cx="15" cy="3" r="3.3" fill="#f5f3ff" stroke="#ddd6fe" />
              <g transform="translate(2,-28)">
                <path d="M8,22 q-11,0 -10,-9 q1,-9 12,-8 q4,-7 14,-4 q10,-4 15,4 q12,0 11,9 q-1,8 -11,8 z" fill="#f5f3ff" stroke="#ddd6fe" />
                <text x="25" y="16" textAnchor="middle" fontSize="10.5" fontWeight="600" fill="#4c1d95">{b.dream}</text>
              </g>
            </g>
          )}
        </g>
      ) : (
        <g className="bubble" transform="translate(12,-70)">
          <rect x="-4" y="-17" width="28" height="22" rx="9" fill="#fffaf0" stroke="#e4e4e2" />
          <text x="10" y="0" textAnchor="middle" fontSize="14">{b.interacting ? "👋" : b.face}</text>
        </g>
      )}
    </g>
  );
}

// Floor, back walls and wall art of one room. The art says what the room is for, so no signs are needed.
function Shell({ r, busy, leftOpen }) {
  const { x0, y0, z, k } = place(r);
  const W = r.w, X = (dx) => x0 + dx * k;
  const quad = (a, b, c, d) => poly([at(a, b, z), at(c, b, z), at(c, d, z), at(a, d, z)]);
  const lines = [];
  if (r.kind === "planks") for (let i = 0.5; i < D; i += 0.5) lines.push(<line key={i} x1={at(x0, y0 + i, z)[0]} y1={at(x0, y0 + i, z)[1]} x2={at(x0 + W, y0 + i, z)[0]} y2={at(x0 + W, y0 + i, z)[1]} stroke="rgba(40,20,10,.2)" />);
  if (r.kind === "tiles") {
    for (let i = 0.85; i < D; i += 0.85) lines.push(<line key={`a${i}`} x1={at(x0, y0 + i, z)[0]} y1={at(x0, y0 + i, z)[1]} x2={at(x0 + W, y0 + i, z)[0]} y2={at(x0 + W, y0 + i, z)[1]} stroke="rgba(255,255,255,.18)" />);
    for (let i = 0.85; i < W; i += 0.85) lines.push(<line key={`b${i}`} x1={at(x0 + i, y0, z)[0]} y1={at(x0 + i, y0, z)[1]} x2={at(x0 + i, y0 + D, z)[0]} y2={at(x0 + i, y0 + D, z)[1]} stroke="rgba(255,255,255,.18)" />);
  }
  const wR = (xa, xb, h0, h1, fill, extra = {}) => <polygon points={faceY(y0, X(xa), X(xb), z + h0, z + h1)} fill={fill} {...extra} />;
  const art = [];
  switch (r.key) {
    case "study":
      art.push(wR(0.5, 2.6, 30, 66, "#24493a", { key: "cb", stroke: "#8a552c", strokeWidth: 3 }));
      art.push(<path key="chalk" d={`M${at(X(0.8), y0, z + 54).join(",")} l18,-9 m6,4 l14,-7 m-30,24 l26,-13`} stroke="#e8f0e8" strokeWidth="1.4" fill="none" />);
      break;
    case "observatory":
      for (const [sx, sh] of [[0.4, 40], [0.9, 70], [1.6, 56], [2.3, 74], [2.9, 46], [3.1, 66]]) art.push(<circle key={`s${sx}`} cx={at(X(sx), y0, z + sh)[0]} cy={at(X(sx), y0, z + sh)[1]} r="1.5" fill="#fde68a" />);
      for (const [sy, sh] of [[0.6, 60], [1.4, 72], [2.2, 50], [2.9, 68]]) art.push(<circle key={`t${sy}`} cx={at(x0, y0 + sy, z + sh)[0]} cy={at(x0, y0 + sy, z + sh)[1]} r="1.5" fill="#fde68a" />);
      art.push(wR(0.3, 1.7, 28, 54, "#f5f3e8", { key: "cp" }));
      art.push(<polyline key="chart" points={[0.4, 0.7, 1.0, 1.3, 1.6].map((dx, i) => at(X(dx), y0, z + 32 + [2, 8, 6, 14, 19][i]).join(",")).join(" ")} stroke={busy ? r.color : "#3f9f5a"} strokeWidth="2" fill="none" />);
      break;
    case "office":
      [[0.4, "#e4572e"], [1.3, "#2b6f8a"]].forEach(([dx, c]) => art.push(wR(dx, dx + 0.7, 36, 64, c, { key: `p${dx}`, stroke: "#fffaf0", strokeWidth: 2.5 })));
      break;
    case "quarters": {
      art.push(wR(0.75, 2.65, 50, 66, "#fffaf0", { key: "restsign", stroke: "#a8754b", strokeWidth: 2 }));
      const [x, y] = at(X(1.7), y0, z + 58);
      art.push(<text key="restlabel" x={x} y={y} textAnchor="middle" fill="#6e4222" fontSize="8" fontWeight="700">QUARTERS</text>);
      break;
    }
    case "writers":
      art.push(wR(0.4, 2.6, 30, 66, "#c08a52", { key: "cork", stroke: "#6e4222", strokeWidth: 3 }));
      [[0.6, 56], [1.1, 44], [1.5, 58], [2.0, 46], [2.2, 58], [0.8, 38]].forEach(([dx, h], i) => art.push(wR(dx, dx + 0.3, h - 8, h, ["#fffaf0", "#fde68a", "#fbcfe8"][i % 3], { key: `c${i}` })));
      break;
    case "atelier":
      [[0.4, 0.9, "#7dd3fc"], [1.5, 0.6, "#fda4af"]].forEach(([dx, w, c]) => art.push(wR(dx, dx + w, 34, 62, c, { key: `f${dx}`, stroke: "#c9a227", strokeWidth: 3 })));
      break;
    case "den":
      art.push(wR(0.3, 3.1, 44, 60, "#1c1430", { key: "film" }));
      for (let i = 0; i < 9; i++) art.push(wR(0.42 + i * 0.3, 0.6 + i * 0.3, 47, 57, busy ? r.color : "#6b5a8a", { key: `fr${i}`, opacity: 0.9 }));
      break;
    case "screening":
      art.push(wR(0.3, 3.1, 24, 72, busy ? "#fff7d6" : "#d9d6cc", { key: "scr", stroke: "#111", strokeWidth: 3, className: busy ? "screen on" : "screen" }));
      break;
    case "post":
      for (let i = 0; i < 5; i++) for (let j = 0; j < 3; j++) art.push(wR(0.4 + i * 0.42, 0.75 + i * 0.42, 28 + j * 14, 39 + j * 14, (i + j) % 3 ? "#a8754b" : "#e879f9", { key: `cb${i}${j}` }));
      break;
    case "workshop":
      art.push(wR(0.4, 2.4, 30, 66, "#d9a066", { key: "peg", stroke: "#8a552c", strokeWidth: 2 }));
      art.push(<path key="tools" d={`M${at(X(0.8), y0, z + 60).join(",")} v20 m14,-20 v16 m14,-16 v22`} stroke="#5b6068" strokeWidth="3" />);
      art.push(<circle key="g1" cx={at(X(2.0), y0, z + 50)[0]} cy={at(X(2.0), y0, z + 50)[1]} r="8" fill="none" stroke="#5b6068" strokeWidth="3" strokeDasharray="3 2" />);
      break;
  }
  if (r.window) art.push(wR(D - 1.15, D - 0.35, 36, 68, "#bfe3f7", { key: "win", stroke: "#fffaf0", strokeWidth: 3 }));
  if (r.lamp) { const [a, b] = at(X(D / 2), y0 + D / 2, z + LH); art.push(<g key="lamp"><line x1={a} y1={b - 40} x2={a} y2={b - 6} stroke="#3b2a20" strokeWidth="1.2" /><path d={`M${a - 9},${b} l4,-8 h10 l4,8z`} fill="#3b2a20" /><circle cx={a} cy={b + 2} r="3" fill="#ffd23f" /></g>); }
  const shade = r.wall === "#1e2a5a" || r.wall === "#2b3448" ? 1 : 0.88;
  return (
    <g>
      <polygon points={quad(x0, y0, x0 + W, y0 + D)} fill={r.floor} />
      {lines}
      {r.kind === "carpet" && <polygon points={quad(x0 + 0.4, y0 + 0.4, x0 + W - 0.4, y0 + D - 0.4)} fill="rgba(255,255,255,.12)" />}
      <polygon points={faceY(y0, x0, x0 + W, z, z + LH)} fill={r.wall} />
      <polygon points={faceY(y0, x0, x0 + W, z, z + 10)} fill="rgba(60,30,15,.25)" />
      {leftOpen ? (
        <>
          <polygon points={faceX(x0, y0, y0 + D, z, z + LH)} fill={r.wall} style={{ filter: `brightness(${shade})` }} />
          <polygon points={faceX(x0, y0, y0 + D, z, z + 10)} fill="rgba(60,30,15,.3)" />
        </>
      ) : <Block x={x0 - 0.04} y={y0 + 0.04} w={0.08} d={D - 0.08} h={8} z={z} {...WOOD} />}
      {art}
    </g>
  );
}

// Furniture of each room as depth-sortable pieces { d, el }.
function furniture(r, busy) {
  const { x0, y0, z, k } = place(r);
  const X = (dx) => x0 + dx * k;
  const out = [];
  const add = (dx, dy, el) => out.push({ d: X(dx) + y0 + dy, el });
  const B = (key, x, y, w, d, h, c) => <Block key={key} x={X(x)} y={y0 + y} w={w * k} d={d} h={h} z={z} {...c} />;
  const E = (key, x, y, h, s, ch) => { const [a, b] = at(X(x), y0 + y, z + h); return <text key={key} x={a} y={b} textAnchor="middle" fontSize={s}>{ch}</text>; };
  const orb = (key, x, y, h) => { const [a, b] = at(X(x), y0 + y, z + h); return <circle key={key} cx={a} cy={b - 6} r="5.5" fill={busy ? r.color : "#3b4252"} className={busy ? "screen on" : "screen"} stroke="#f1e4d0" />; };
  const shelf = (key, x, w) => (
    <g key={key}>{B(`${key}b`, x, 0.02, w, 0.32, 62, DARK)}
      {[8, 24, 40].flatMap((h0, row) => Array.from({ length: Math.floor((w * k) / 0.2) }, (_, i) => (
        <polygon key={`${row}-${i}`} points={faceY(y0 + 0.34, X(x) + 0.06 + i * 0.2, X(x) + 0.2 + i * 0.2, z + h0, z + h0 + 12 - ((i + row) % 3) * 2)} fill={BOOKS[(i + row * 2) % 6]} />)))}
    </g>);
  const P = (key, kind, x, y) => <Prop key={key} kind={kind} x={X(x)} y={y0 + y} z={z} />;
  switch (r.key) {
    case "library":
      add(1.0, 0.3, shelf("s1", 0.2, 1.6));
      add(0.4, 2.2, <g key="globe">{B("gs", 0.15, 1.95, 0.45, 0.45, 14, WOOD)}{E("ge", 0.37, 2.17, 16, 20, "🌐")}</g>);
      add(2.5, 1.6, <g key="dk">{B("d", 2.0, 1.35, 1.0, 0.6, 18, WOOD)}{orb("o", 2.7, 1.6, 18)}</g>);
      break;
    case "study":
      add(0.3, 2.2, B("cab", 0.05, 1.8, 0.45, 0.8, 40, STEEL));
      add(2.5, 1.6, <g key="lec">{B("l", 2.15, 1.35, 0.7, 0.6, 26, DARK)}{orb("o", 2.5, 1.6, 26)}</g>);
      break;
    case "office":
      add(0.4, 2.0, P("pl", "plant", 0.35, 2.0));
      add(2.4, 1.6, <g key="dk">{B("d", 1.8, 1.3, 1.3, 0.7, 20, DARK)}{E("c", 2.2, 1.65, 20, 15, "🎬")}{orb("o", 2.85, 1.55, 20)}</g>);
      add(2.6, 2.4, B("ch", 2.35, 2.05, 0.4, 0.35, 12, RED));
      break;
    case "observatory":
      add(2.7, 0.6, (() => { const [a, b] = at(X(2.7), y0 + 0.6, z); return (
        <g key="tel" transform={`translate(${a},${b})`}><path d="M0,-30 l-9,30 M0,-30 l9,30 M0,-30 l0,30" stroke="#f1e4d0" strokeWidth="2" />
          <rect x="-26" y="-50" width="40" height="11" rx="5" transform="rotate(-28)" fill="#2b4c7e" stroke="#c9a227" strokeWidth="2" /></g>); })());
      add(2.5, 1.7, <g key="tb">{B("d", 2.05, 1.4, 0.9, 0.7, 16, WOOD)}{orb("o", 2.5, 1.75, 16)}</g>);
      break;
    case "writers":
      add(0.35, 2.1, (() => { const [a, b] = at(X(0.35), y0 + 2.0, z); return (
        <g key="mic" transform={`translate(${a},${b})`}><ellipse cx="0" cy="0" rx="8" ry="3" fill="#3b2a20" /><rect x="-1.2" y="-40" width="2.4" height="40" fill="#3b2a20" />
          <rect x="-4" y="-50" width="8" height="12" rx="4" fill={busy ? r.color : "#5b6068"} /></g>); })());
      add(2.5, 1.6, <g key="dk">{B("d", 1.9, 1.3, 1.2, 0.65, 18, WOOD)}{orb("o", 2.85, 1.55, 18)}</g>);
      add(3.0, 0.45, P("b", "barrel", 3.0, 0.45));
      break;
    case "atelier":
      add(0.3, 2.2, <g key="paint">{B("ps", 0.05, 1.8, 0.45, 0.8, 22, WOOD)}{["#d9483b", "#2b6f8a", "#c9a227"].map((c, i) => { const [a, b] = at(X(0.27), y0 + 1.95 + i * 0.25, z + 22); return <circle key={c} cx={a} cy={b - 3} r="3.5" fill={c} />; })}</g>);
      add(2.5, 1.7, (() => { const [a, b] = at(X(2.5), y0 + 1.6, z); return (
        <g key="easel" transform={`translate(${a},${b})`}><path d="M-12,0 l10,-50 M12,0 l-10,-50 M0,0 l0,-46" stroke="#8a552c" strokeWidth="3" />
          <rect x="-15" y="-48" width="30" height="24" fill={busy ? r.color : "#fffaf0"} stroke="#c9a227" strokeWidth="2" className={busy ? "screen on" : "screen"} /></g>); })());
      add(2.95, 0.45, P("pl", "plant", 2.95, 0.45));
      break;
    case "den":
      add(0.4, 2.2, (() => { const [a, b] = at(X(0.45), y0 + 2.1, z); return <ellipse key="bean" cx={a} cy={b - 6} rx="16" ry="10" fill="#fb923c" opacity=".85" />; })());
      add(2.5, 1.6, <g key="lt">{B("l", 1.95, 1.3, 1.1, 0.7, 20, DARK)}<polygon points={poly([at(X(2.05), y0 + 1.38, z + 20), at(X(2.95), y0 + 1.38, z + 20), at(X(2.95), y0 + 1.92, z + 20), at(X(2.05), y0 + 1.92, z + 20)])} fill={busy ? "#fff7d6" : "#9a9aa8"} className={busy ? "screen on" : "screen"} /></g>);
      break;
    case "screening":
      for (const [i, sx] of [0.4, 1.0, 1.6].entries()) add(sx + 0.2, 2.9, B(`seat${i}`, sx, 2.65, 0.45, 0.4, 12, RED));
      add(2.7, 2.0, <g key="proj">{B("ps", 2.5, 1.8, 0.45, 0.45, 22, STEEL)}{E("pj", 2.72, 2.02, 24, 16, "📽️")}</g>);
      break;
    case "post":
      add(0.35, 2.2, <g key="parcels">{B("p1", 0.08, 1.8, 0.5, 0.5, 14, { top: "#d9a066", left: "#b8733f", right: "#9a5c2e" })}{B("p2", 0.12, 1.85, 0.4, 0.4, 26, { top: "#e3b57a", left: "#c48a4f", right: "#a86f3a" })}</g>);
      add(2.5, 1.6, <g key="sort">{B("d", 1.9, 1.3, 1.2, 0.65, 18, WOOD)}{E("mb", 2.3, 1.62, 18, 15, "📮")}{orb("o", 2.85, 1.55, 18)}</g>);
      break;
    case "archive":
      for (const [i, sx] of [0.3, 1.0, 1.7].entries()) add(sx + 0.3, 0.3, <g key={`fc${i}`}>{B(`f${i}`, sx, 0.05, 0.55, 0.42, 46, STEEL)}{[12, 26, 40].map((h) => <polygon key={h} points={faceY(y0 + 0.47, X(sx) + 0.12, X(sx) + 0.32, z + h - 3, z + h)} fill="#3b4252" />)}</g>);
      add(2.5, 1.7, <g key="cat">{B("d", 2.0, 1.4, 1.0, 0.6, 16, WOOD)}{orb("o", 2.5, 1.7, 16)}</g>);
      break;
    case "workshop":
      add(0.4, 2.2, B("anvil", 0.15, 1.95, 0.5, 0.4, 16, STEEL));
      add(2.3, 1.5, B("w", 1.7, 1.2, 1.4, 0.6, 20, STEEL));
      add(2.9, 2.9, P("c", "crate", 2.9, 2.9));
      break;
    case "stairs":
      for (let i = 0; i < 6; i++) add(0.5 + i * 0.45 + 1.5, 1.6, B(`st${i}`, 0.4 + i * 0.45, 1.2, 0.45, 1.0, 12 + i * 12, WOOD));
      add(3.0, 2.9, P("pl", "plant", 3.0, 2.9));
      break;
    case "quarters":
      for (let i = 0; i < REST_BEDS.length; i++) {
        const col = i % 4, row = Math.floor(i / 4), x = 0.15 + col * 0.78, y = 0.32 + row * 0.88;
        add(x + 0.35, y + 0.2, <g key={`bed${i}`}>
          {B(`frame${i}`, x, y, 0.58, 0.46, 7, WOOD)}
          <Block x={X(x + 0.04)} y={y0 + y + 0.04} w={0.5 * k} d={0.37} h={10} z={z} top={BOOKS[i % BOOKS.length]} left="#a8754b" right="#8b5e3c" />
          <Block x={X(x + 0.06)} y={y0 + y + 0.06} w={0.18 * k} d={0.2} h={12} z={z} top="#fffaf0" left="#e5d9c3" right="#d6c7ad" />
        </g>);
      }
      break;
  }
  return out;
}

export default function Office() {
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);
  const [tick, setTick] = useState(0);
  const [hover, setHover] = useState(null);
  const [walking, setWalking] = useState(false);
  const [journeys, setJourneys] = useState({});
  const [encounters, setEncounters] = useState({});
  const journeyRef = useRef({});
  const journeyTimers = useRef(new Map());
  const workerStates = useRef(new Map());
  const encounterAt = useRef(new Map());
  const encounterTimers = useRef(new Map());
  const updateJourney = (name, trip) => {
    const next = { ...journeyRef.current };
    if (trip) next[name] = trip;
    else delete next[name];
    journeyRef.current = next;
    setJourneys(next);
  };
  const stopJourney = (name) => {
    const timers = journeyTimers.current.get(name);
    for (const timer of timers || []) clearTimeout(timer);
    journeyTimers.current.delete(name);
    if (journeyRef.current[name]) updateJourney(name, null);
  };
  const startJourney = (worker, room, index, direction) => {
    stopJourney(worker.name);
    const route = commuteRoute(room, index);
    if (direction === "to-quarters") route.reverse();
    const points = [journeyRef.current[worker.name]?.position || route[0], ...route.slice(1)];
    updateJourney(worker.name, { position: points[0], direction });
    const timers = [];
    const stagger = (index % 4) * 220;
    points.slice(1).forEach((position, step) => {
      timers.push(setTimeout(() => {
        updateJourney(worker.name, { ...journeyRef.current[worker.name], position });
      }, stagger + (step + 1) * 850));
    });
    timers.push(setTimeout(() => stopJourney(worker.name), stagger + Math.max(1, points.length - 1) * 850 + 700));
    journeyTimers.current.set(worker.name, timers);
  };
  useEffect(() => {
    let alive = true;
    const still = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    const load = () => fetch("/api/workers").then((r) => r.json())
      .then((d) => {
        if (!alive) return;
        if (d.error) { setError(d.error); return; }
        for (const [index, worker] of (d.workers || []).entries()) {
          const previous = workerStates.current.get(worker.name);
          const room = ROLES.find((r) => r.match.test(worker.name));
          if (room && !still) {
            if (previous === undefined && worker.state === "working") startJourney(worker, room, index, "to-office");
            else if (previous !== undefined && previous !== "working" && worker.state === "working") startJourney(worker, room, index, "to-office");
            else if (previous === "working" && worker.state !== "working" && worker.state !== "down") startJourney(worker, room, index, "to-quarters");
          }
          if (worker.state === "down") stopJourney(worker.name);
          workerStates.current.set(worker.name, worker.state);
        }
        setData(d);
        setError(null);
      })
      .catch((e) => alive && setError(e.message));
    load();
    const t = setInterval(load, 4000);
    const w = still ? null : setInterval(() => { setTick((n) => n + 1); setWalking(true); setTimeout(() => setWalking(false), 1800); }, 3500);
    return () => {
      alive = false;
      clearInterval(t);
      if (w) clearInterval(w);
      for (const timers of journeyTimers.current.values()) timers.forEach(clearTimeout);
      for (const timer of encounterTimers.current.values()) clearTimeout(timer);
    };
  }, []);
  useEffect(() => {
    const moving = Object.entries(journeys);
    for (let i = 0; i < moving.length; i++) for (let j = i + 1; j < moving.length; j++) {
      const [aName, a] = moving[i], [bName, b] = moving[j];
      if (Math.hypot(a.position[0] - b.position[0], a.position[1] - b.position[1]) > 34) continue;
      const pair = [aName, bName].sort().join(":");
      if (Date.now() - (encounterAt.current.get(pair) || 0) < 5000) continue;
      encounterAt.current.set(pair, Date.now());
      setEncounters((current) => ({ ...current, [aName]: true, [bName]: true }));
      const old = encounterTimers.current.get(pair);
      if (old) clearTimeout(old);
      encounterTimers.current.set(pair, setTimeout(() => {
        setEncounters((current) => ({ ...current, [aName]: false, [bName]: false }));
      }, 1200));
    }
  }, [journeys]);

  let fix = 0;
  const workshop = ROOMS.find((r) => r.key === "workshop"), ws = place(workshop);
  const bots = (data?.workers || []).map((w, wi) => {
    const r = ROLES.find((x) => x.match.test(w.name));
    if (!r) return null;
    const m = mood(w);
    const { x0, y0, z, k } = place(r);
    const journey = journeys[w.name];
    let spot, lz = z, lift = 0, level = r.level;
    if (journey) {
      spot = [x0 + SPOTS[0][0] * k, y0 + SPOTS[0][1]];
      return { ...w, ...r, ...m, spot, position: journey.position, z, level, lift, dream: null, walking: true, inTransit: true,
        direction: journey.direction, interacting: Boolean(encounters[w.name]) };
    }
    if (m.mood === "broken") { const [fx, fy] = FIX[fix++ % FIX.length]; spot = [ws.x0 + fx * ws.k, ws.y0 + fy]; lz = ws.z; level = workshop.level; }
    else if (w.state === "working") {
      // walk to the next spot each step, facing the way it is heading (screen x of the new spot vs the last one)
      const [sx, sy] = SPOTS[(tick + wi * 2) % SPOTS.length], [px, py] = SPOTS[(tick + wi * 2 + SPOTS.length - 1) % SPOTS.length];
      spot = [x0 + sx * k, y0 + sy];
      return { ...w, ...r, ...m, spot, z, level, lift, dream: null, walking, flip: (sx * k - sy) < (px * k - py), interacting: Boolean(encounters[w.name]) };
    } else {
      const i = wi % REST_BEDS.length;
      spot = REST_BEDS[i];
      lz = QUARTERS.level * LH; level = QUARTERS.level; lift = (i % 2) * 6;
    }
    return { ...w, ...r, ...m, spot, z: lz, level, lift, dream: dreamOf(w), interacting: Boolean(encounters[w.name]) };
  }).filter(Boolean);

  const active = bots.filter((b) => BUSY.includes(b.mood));
  const busyRoles = new Set(active.map((b) => b.role));
  const bot = (b) => ({ d: b.position ? b.position[1] : b.spot[0] + b.spot[1] + 0.05, el: <Bot key={b.name} b={b} onHover={setHover} /> });
  const level = (L) => {
    const rooms = ROOMS.filter((r) => r.level === L);
    const { x0, x1 } = rows[L];
    const pieces = [...rooms.flatMap((r) => furniture(r, busyRoles.has(r.role))), ...bots.filter((b) => b.level === L && !b.inTransit).map(bot)].sort((a, b) => a.d - b.d);
    return (
      <g key={`L${L}`}>
        {L > 0 ? <Block x={x0} y={-L * D} w={x1 - x0} d={D} h={L * LH} top="none" left="#e7e2da" right="#d6d0c6" />
          : <>
            <polygon points={poly([at(x0, D), at(x1, D), at(x1, D, -SLAB), at(x0, D, -SLAB)])} fill="#d6d0c6" />
            <polygon points={poly([at(x1, 0), at(x1, D), at(x1, D, -SLAB), at(x1, 0, -SLAB)])} fill="#c4bdb2" />
          </>}
        {rooms.map((r) => <Shell key={r.key} r={r} busy={busyRoles.has(r.role)} leftOpen={!rooms.some((o) => Math.abs(o.x + o.w - r.x) < 0.01)} />)}
        {pieces.map((p) => p.el)}
      </g>
    );
  };

  // The garden is a shared break area; workers sleep in the house's quarters.
  const [gx0, gy0, gx1, gy1] = GARDEN;
  const garden = [
    { d: CAMPFIRE[0] + CAMPFIRE[1], el: (() => { const [a, b] = at(...CAMPFIRE); return (
      <g key="fire" transform={`translate(${a},${b})`}><ellipse cx="0" cy="0" rx="18" ry="7" fill="#9a928a" />
        <path d="M-12,-2 l24,-6 M-12,-8 l24,6" stroke="#7a4a2a" strokeWidth="4" />
        <path className="core" d="M0,-30 q10,12 6,22 q-6,6 -12,0 q-4,-10 6,-22z" fill="#ff8a1f" /><path className="core" d="M0,-20 q5,8 3,13 q-3,3 -6,0 q-2,-6 3,-13z" fill="#ffd23f" /></g>); })() },
    { d: gx0 + 0.3 + gy1 - 0.3, el: <Prop key="l1" kind="lantern" x={gx0 + 0.25} y={gy1 - 0.25} /> },
    { d: gx1 - 0.3 + gy0 + 0.3, el: <Prop key="l2" kind="lantern" x={gx1 - 0.3} y={gy0 + 0.3} /> },
    { d: gx1 - 0.6 + gy0 + 0.6, el: <Tree key="t1" x={gx1 - 0.7} y={gy0 + 0.7} s={0.85} /> },
    { d: gx0 + 0.5 + gy0 + 0.5, el: <Tree key="t2" x={gx0 + 0.6} y={gy0 + 0.5} s={0.7} /> },
  ].sort((a, b) => a.d - b.d);

  const travelers = bots.filter((b) => b.inTransit).sort((a, b) => a.position[1] - b.position[1]);

  const hb = bots.find((b) => b.name === hover);
  const tip = hb && (() => {
    const [a, b] = hb.position || at(hb.spot[0], hb.spot[1], hb.z);
    const l1 = hb.role;
    const activity = hb.inTransit ? `walking to ${hb.direction === "to-office" ? "the office" : "the quarters"}` : hb.say;
    const l2 = `${activity}${hb.job_target ? `, ${hb.job_target.replace(/^P-\d{4}-\d{2}-/, "P-")}` : ""}`;
    const w = Math.max(l1.length * 6.6, l2.length * 5.7) + 20;
    return (
      <g pointerEvents="none" transform={`translate(${a},${b - 96})`}>
        <rect x={-w / 2} y="-30" width={w} height="38" rx="8" fill="#fff" stroke="#e4e4e2" />
        <text x="0" y="-15" textAnchor="middle" className="tip1">{l1}</text>
        <text x="0" y="1" textAnchor="middle" className="tip2">{l2}</text>
      </g>
    );
  })();

  return (
    <section className="house-screen">
      {error && <p className="error">Can't reach the workers right now: {error}</p>}
      <div className="floor2">
        <div className="house-status">
          <strong>F.P.House</strong>
          <span>{active.length} working</span>
          <span>{data?.jobs.queued || 0} queued</span>
          {!!data?.jobs.dead && <span className="house-alert">{data.jobs.dead} need attention</span>}
        </div>
        <svg viewBox="0 0 1180 810" role="group" aria-label={`Cutaway house: ${active.length} workers active, with sleeping quarters, studios, and publishing rooms.`}>
          <ellipse cx="585" cy={at(10, D)[1] + SLAB + 6} rx="540" ry="28" fill="rgba(0,0,0,.045)" />
          <Tree x={0.1} y={D + 0.2} s={0.75} />
          {level(3)}{level(2)}{level(1)}
          <polygon points={poly([at(gx0, gy0), at(gx1, gy0), at(gx1, gy1), at(gx0, gy1)])} fill="#9cc58a" />
          <polygon points={poly([at(gx0, gy1), at(gx1, gy1), at(gx1, gy1, -8), at(gx0, gy1, -8)])} fill="#7aa86a" />
          <polygon points={poly([at(gx1, gy0), at(gx1, gy1), at(gx1, gy1, -8), at(gx1, gy0, -8)])} fill="#6a965a" />
          {level(0)}
          <path d={`M${at(12.2, 2.0).join(",")} L${at(gx0 + 0.2, 2.0).join(",")}`} stroke="#e7dcc8" strokeWidth="10" strokeLinecap="round" />
          {garden.map((p) => p.el)}
          {travelers.map((b) => bot(b).el)}
          {tip}
        </svg>
      </div>
      <p className="house-caption">{data ? `${active.length} of ${bots.length} crew on shift · Workers head to their desks when jobs arrive and return to the quarters after.` : "Connecting to the crew…"}</p>
    </section>
  );
}
