"use client";
import { useEffect, useRef, useState } from "react";
import { shouldReturnToQuarters } from "../../lib/worker-room.mjs";

// Isometric production village. Workers stay in their assigned huts until their idle timer expires.
const TW = 52, TH = 18, OX = 590, OY = 400, LH = 72, SLAB = 20, D = 3.4;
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

const ROOM_COLUMNS = 5, ROOM_SPACING = 4, ROOM_WIDTH = 3.3, BED_COLUMNS = 5;
const BED_COUNT = 20, BED_START_X = 0.15, BED_START_Y = 0.1, BED_SPACING_X = 0.58, BED_SPACING_Y = 0.76;
const ROOM_LABELS = {
  research: "Research Cabin", topic_qa: "Fact-check Studio", script: "Script Studio", storyboard: "Storyboard Studio",
  archiver: "Archive Cabin", assets: "Footage Atelier", animate: "Animation Studio",
  "tts+subtitles": "Voice & Caption Booth", playback_check: "Screening Room", render: "Editing Studio",
  "schedule+publish+verify": "Publishing Office", start_production: "Production Office",
  "analytics+portfolio": "Analytics House", "video_qa+metadata+bot_review": "Quality Lab",
  "watchdog+report": "Operations Watch", noop: "Utility Hut", sleep: "Utility Hut", fail: "Retry Workshop",
};
const ROOM_COLORS = ["#38bdf8", "#a78bfa", "#f2b33d", "#34d399", "#fb923c", "#60a5fa", "#e879f9", "#f472b6", "#facc15", "#fb7185"];
const ROOM_DECOR = [
  ["research", "library"], ["topic_qa", "study"], ["script", "writers"], ["storyboard", "storyboard"],
  ["archiver", "archive"], ["assets", "atelier"], ["animate", "den"], ["tts", "screening"],
  ["subtitles", "screening"], ["playback_check", "screening"], ["render", "workshop"],
  ["schedule", "post"], ["publish", "post"], ["verify", "post"], ["start_production", "office"],
  ["analytics", "observatory"], ["portfolio", "observatory"], ["video_qa", "reviewlab"],
  ["metadata", "reviewlab"], ["bot_review", "reviewlab"], ["watchdog", "observatory"], ["report", "archive"],
];
const place = (r) => ({ x0: r.x, y0: r.y, z: 0, k: r.w / D });
const roomDecor = (kind = "") => ROOM_DECOR.find(([token]) => kind.includes(token))?.[1] || "utility";
const roomLabel = (kind = "") => ROOM_LABELS[kind] || kind.split("+").map((part) => part.replaceAll("_", " ")).join(" & ") || "Worker Hut";
function workerRooms(workers) {
  const totals = new Map(), seen = new Map();
  for (const worker of workers) totals.set(worker.kind, (totals.get(worker.kind) || 0) + 1);
  return workers.map((worker, index) => {
    const column = index % ROOM_COLUMNS, row = Math.floor(index / ROOM_COLUMNS);
    const decorKey = roomDecor(worker.state === "working" && worker.job_kind ? worker.job_kind : worker.kind || "");
    const ordinal = seen.get(worker.kind) || 0;
    seen.set(worker.kind, ordinal + 1);
    const label = roomLabel(worker.kind || "");
    return {
      ...worker,
      key: worker.name,
      workerName: worker.name,
      role: totals.get(worker.kind) > 1 ? `${label} #${ordinal + 1}` : label,
      decorKey,
      color: ROOM_COLORS[index % ROOM_COLORS.length],
      level: 0,
      x: column * ROOM_SPACING,
      y: row * ROOM_SPACING,
      w: ROOM_WIDTH,
      wall: decorKey === "screening" || decorKey === "observatory" ? "#697180" : "#d6c39f",
      floor: decorKey === "screening" ? "#7a2e3a" : "#a86f42",
      kind: decorKey === "screening" || decorKey === "observatory" ? "tiles" : "planks",
      window: index % 2 === 0,
      lamp: index % 2 === 1,
    };
  });
}
function makeQuarters(workerCount) {
  const rows = Math.max(1, Math.ceil(workerCount / ROOM_COLUMNS));
  return { key: "quarters", role: "Sleeping quarters", decorKey: "quarters", x: 8, y: rows * ROOM_SPACING, w: 5.6, level: 0, wall: "#d6c39f", floor: "#a86f42", kind: "planks", window: true };
}
function restBeds(quarters) {
  const { x0, k } = place(quarters);
  return Array.from({ length: BED_COUNT }, (_, i) => {
    const col = i % BED_COLUMNS, row = Math.floor(i / BED_COLUMNS);
    return [x0 + (BED_START_X + 0.14 + col * BED_SPACING_X) * k, quarters.y + BED_START_Y + 0.15 + row * BED_SPACING_Y];
  });
}

// Where a working bot walks inside its room (local tile coords at the 3.4-tile reference width).
const SPOTS = [[1.5, 1.05], [1.0, 2.25], [2.5, 2.45]];
const commuteRoute = (room, bedIndex, quarters) => {
  const beds = restBeds(quarters), [bedX, bedY] = beds[bedIndex % beds.length], { x0, y0, k } = place(room);
  const [spotX, spotY] = SPOTS[bedIndex % SPOTS.length];
  const pathX = ROOM_COLUMNS * ROOM_SPACING / 2 + 1.6;
  const pathRows = Array.from({ length: Math.ceil(quarters.y / ROOM_SPACING) }, (_, i) => (i + 1) * ROOM_SPACING - 0.5)
    .filter((y) => y >= y0 + D + 0.1 && y < quarters.y - 0.5).sort((a, b) => b - a);
  return [
    at(bedX, bedY),
    at(bedX, quarters.y - 0.5),
    at(pathX, quarters.y - 0.5),
    ...pathRows.map((y) => at(pathX, y)),
    at(x0 + room.w / 2, y0 + D + 0.2),
    at(x0 + spotX * k, y0 + spotY),
  ];
};
const BUSY = ["focused", "intense", "stressed"];
const pathTiles = (workerRows) => [
  ...Array.from({ length: workerRows + 1 }, (_, row) => (row + 1) * ROOM_SPACING - 0.5)
    .flatMap((y, row) => Array.from({ length: 33 }, (_, i) => ({ x: -0.5 + i * 0.65, y, key: `h${row}-${i}` }))),
  ...Array.from({ length: Math.ceil((workerRows * ROOM_SPACING + 4.5) / 0.65) }, (_, i) => ({ x: ROOM_COLUMNS * ROOM_SPACING / 2 + 1.6, y: -0.5 + i * 0.65, key: `v${i}` })),
];
const treePositions = (quarters) => [[-0.3, 2.2], [20.2, 1.8], [-0.4, 8], [20.2, 8], [1.4, quarters.y + 3.6], [20, quarters.y + 3.6]];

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
  if (shouldReturnToQuarters(w)) return { mood: "sleepy", face: "😴", say: "sleeping in the quarters" };
  if (w.last_status === "done" && w.last_ago_s != null && w.last_ago_s < 60) return { mood: "happy", face: "😄", say: "just finished a job" };
  if ((w.last_status === "dead" || w.last_status === "failed") && w.last_ago_s != null && w.last_ago_s < 900) return { mood: "upset", face: "😠", say: "a job failed" };
  const minutes = Number.isFinite(w.last_ago_s) ? Math.max(1, Math.ceil((900 - w.last_ago_s) / 60)) : null;
  return { mood: "idle", face: "…", say: minutes == null ? "idle in workroom" : `idle · quarters in ${minutes}m` };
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
  return null;
}

function Roof({ r }) {
  const { x0, y0, z } = place(r), x1 = x0 - 0.22, x2 = x0 + r.w + 0.22;
  const back = y0 - 0.32, ridge = y0 + D / 2, front = y0 + D + 0.22;
  const eave = z + LH + 3, peak = z + LH + 25;
  const backFace = poly([at(x1, back, eave), at(x2, back, eave), at(x2, ridge, peak), at(x1, ridge, peak)]);
  const frontFace = poly([at(x1, ridge, peak), at(x2, ridge, peak), at(x2, front, eave), at(x1, front, eave)]);
  const tiles = [];
  for (let i = 1; i < 10; i++) {
    const x = x1 + ((x2 - x1) * i) / 10;
    tiles.push(<line key={`seam-b-${i}`} x1={at(x, back, eave)[0]} y1={at(x, back, eave)[1]} x2={at(x, ridge, peak)[0]} y2={at(x, ridge, peak)[1]} />);
    tiles.push(<line key={`seam-f-${i}`} x1={at(x, ridge, peak)[0]} y1={at(x, ridge, peak)[1]} x2={at(x, front, eave)[0]} y2={at(x, front, eave)[1]} />);
  }
  for (let i = 1; i < 5; i++) {
    const t = i / 5, backY = back + (ridge - back) * t, frontY = ridge + (front - ridge) * t;
    const backZ = eave + (peak - eave) * t, frontZ = peak - (peak - eave) * t;
    tiles.push(<line key={`row-b-${i}`} x1={at(x1, backY, backZ)[0]} y1={at(x1, backY, backZ)[1]} x2={at(x2, backY, backZ)[0]} y2={at(x2, backY, backZ)[1]} />);
    tiles.push(<line key={`row-f-${i}`} x1={at(x1, frontY, frontZ)[0]} y1={at(x1, frontY, frontZ)[1]} x2={at(x2, frontY, frontZ)[0]} y2={at(x2, frontY, frontZ)[1]} />);
  }
  return (
    <g className="hut-roof">
      <polygon points={backFace} fill="#c65d3d" stroke="#633729" strokeWidth="2" />
      <polygon points={frontFace} fill="#9d4030" stroke="#633729" strokeWidth="2" />
      <polygon points={poly([at(x1, back, eave), at(x1, front, eave), at(x1, ridge, peak)])} fill="#d9a36c" stroke="#633729" strokeWidth="2" />
      <g fill="none" stroke="#e38b58" strokeWidth="1.2" opacity=".8">{tiles}</g>
      <line x1={at(x1, ridge, peak)[0]} y1={at(x1, ridge, peak)[1]} x2={at(x2, ridge, peak)[0]} y2={at(x2, ridge, peak)[1]} stroke="#6b382c" strokeWidth="3" />
    </g>
  );
}

function Tree({ x, y }) {
  const [cx, cy] = at(x, y, 0);
  return (
    <g className="village-tree">
      <ellipse cx={cx} cy={cy + 3} rx="19" ry="7" fill="rgba(17,35,18,.28)" />
      <Block x={x - 0.13} y={y - 0.13} w={0.26} d={0.26} h={20} top="#a87543" left="#7c4c2b" right="#613a25" />
      <Block x={x - 0.58} y={y - 0.58} w={1.16} d={1.16} h={22} z={17} top="#58b94b" left="#33883e" right="#287239" />
      <Block x={x - 0.43} y={y - 0.43} w={0.86} d={0.86} h={19} z={39} top="#70cb56" left="#409443" right="#32803c" />
      <Block x={x - 0.25} y={y - 0.25} w={0.5} d={0.5} h={16} z={58} top="#8bd35c" left="#4ba348" right="#37833e" />
      <Block x={x - 0.78} y={y - 0.12} w={0.4} d={0.4} h={13} z={27} top="#55ae49" left="#32803b" right="#286b35" />
      <Block x={x + 0.38} y={y + 0.12} w={0.4} d={0.4} h={13} z={28} top="#62bd4d" left="#3b8c3d" right="#2f7738" />
    </g>
  );
}

function Face({ m }) {
  const ink = "#3b2a20", red = "#b91c1c";
  const eyes = {
    idle: <><rect x="-8" y="-2" width="5" height="2" rx="1" /><rect x="3" y="-2" width="5" height="2" rx="1" /></>,
    focused: <><rect x="-8" y="-3" width="5" height="2.5" rx="1" /><rect x="3" y="-3" width="5" height="2.5" rx="1" /></>,
    intense: <><path d="M-9,-6 l6,2 M9,-6 l-6,2" stroke={ink} strokeWidth="1.8" /><circle cx="-5" cy="-1" r="1.8" /><circle cx="5" cy="-1" r="1.8" /></>,
    stressed: <><circle cx="-5" cy="-2" r="2.6" fill="#fff" stroke={ink} /><circle cx="5" cy="-2" r="2.6" fill="#fff" stroke={ink} /></>,
    happy: <path d="M-9,-1 q3.5,-5 7,0 M2,-1 q3.5,-5 7,0" stroke={ink} strokeWidth="2" fill="none" />,
    upset: <><path d="M-9,-7 l6,3 M9,-7 l-6,3" stroke={red} strokeWidth="2" /><circle cx="-5" cy="-1" r="1.8" /><circle cx="5" cy="-1" r="1.8" /></>,
    sleepy: <path d="M-9,-1 q3,2 6,0 M3,-1 q3,2 6,0" stroke={ink} strokeWidth="1.8" fill="none" />,
    broken: <path d="M-8,-5 l5,5 M-3,-5 l-5,5 M3,-5 l5,5 M8,-5 l-5,5" stroke={red} strokeWidth="1.8" />,
  }[m];
  const mouth = {
    idle: <path d="M-3,5 h6" stroke={ink} strokeWidth="1.6" />,
    focused: <path d="M-3,5 h6" stroke={ink} strokeWidth="1.6" />, intense: <path d="M-4,6 h8" stroke={ink} strokeWidth="2" />,
    stressed: <path d="M-5,6 q2.5,-2.5 5,0 q2.5,2.5 5,0" stroke={ink} strokeWidth="1.6" fill="none" />,
    happy: <path d="M-5,3 q5,6 10,0" stroke={ink} strokeWidth="2" fill="#e8798a" />,
    upset: <path d="M-5,7 q5,-5 10,0" stroke={red} strokeWidth="2" fill="none" />,
    sleepy: <ellipse cx="0" cy="5" rx="1.8" ry="2.2" fill="none" stroke={ink} strokeWidth="1.4" />,
    broken: <path d="M-5,6 l2.5,-2 l2.5,2 l2.5,-2 l2.5,2" stroke={red} strokeWidth="1.6" fill="none" />,
  }[m];
  return <g fill={ink}>{eyes}{mouth}</g>;
}

// Each worker is a small role-colored automaton with a status face and chest badge.
function Bot({ b, onHover }) {
  const [x, y] = b.position || at(b.spot[0], b.spot[1], b.z);
  return (
    <g className={`bot2 m-${b.mood}${b.walking ? " walking" : ""}${b.inTransit ? " in-transit" : ""}${b.interacting ? " interacting" : ""}`} style={{ transform: `translate(${x}px, ${y}px)` }} tabIndex={0} role="img"
       aria-label={`${b.role}: ${b.interacting ? "greeting another worker" : b.say}${b.dream ? ` (${b.dream})` : ""}${b.job_target ? ` (${b.job_target})` : ""}`}
       onMouseEnter={() => onHover(b.name)} onMouseLeave={() => onHover(null)} onFocus={() => onHover(b.name)} onBlur={() => onHover(null)}>
      <rect x="-16" y="-66" width="32" height="70" fill="transparent" />
      <ellipse cx="0" cy="1" rx="11" ry="4" fill="rgba(20,10,10,.25)" />
      <g transform={`scale(${b.flip ? -0.82 : 0.82},0.82)`}>
        <g className="sprite">
          <rect className="leg l" x="-7" y="-8" width="5" height="8" fill="#46545a" stroke="#1f2c31" strokeWidth="1.5" />
          <rect className="leg r" x="2" y="-8" width="5" height="8" fill="#64747a" stroke="#1f2c31" strokeWidth="1.5" />
          <path d="M-9,-1 h8 v3 h-9z M1,-1 h8 v3 h-9z" fill="#27353a" />
          <g className="arm l"><rect x="-17" y="-27" width="6" height="14" fill="#73848a" stroke="#27353a" strokeWidth="1.5" /><rect x="-17" y="-27" width="6" height="4" fill={b.color} /><circle cx="-14" cy="-11" r="3" fill="#d4d7cf" stroke="#27353a" strokeWidth="1.4" /></g>
          <g className="arm r"><rect x="11" y="-27" width="6" height="14" fill="#73848a" stroke="#27353a" strokeWidth="1.5" /><rect x="11" y="-27" width="6" height="4" fill={b.color} /><circle cx="14" cy="-11" r="3" fill="#d4d7cf" stroke="#27353a" strokeWidth="1.4" /></g>
          <path d="M-12,-27 h24 l3,22 h-30z" fill="#85949a" stroke="#27353a" strokeWidth="2" />
          <path d="M-10,-25 h20 v5 h-20z" fill={b.color} />
          <rect x="-7" y="-17" width="14" height="10" fill="#263941" stroke="#1f2c31" strokeWidth="1.2" />
          <text x="0" y="-10" textAnchor="middle" fontSize="7" fontWeight="800" fill="#f8f2d8">{b.role?.slice(0, 1) || "B"}</text>
          <line x1="0" y1="-50" x2="0" y2="-60" stroke="#46545a" strokeWidth="3" />
          <circle cx="0" cy="-62" r="3.5" fill={b.mood === "broken" ? "#ef4444" : b.color} stroke="#27353a" strokeWidth="1.2" />
          <rect x="-14" y="-51" width="28" height="24" fill="#b9c5c6" stroke="#27353a" strokeWidth="2" />
          <path d="M10,-50 h4 v22 h-4z" fill="#7c8b91" />
          <rect x="-10" y="-47" width="20" height="15" rx="2" fill="#263941" stroke="#15272c" strokeWidth="1.2" />
          <g transform="translate(0,-40) scale(.62)"><Face m={b.mood} /></g>
          <rect x="-17" y="-43" width="3" height="8" fill={b.color} />
          <rect x="14" y="-43" width="3" height="8" fill={b.color} />
          {b.mood === "stressed" && <path className="sweat" d="M13,-44 q3,5 0,8 q-3,-3 0,-8z" fill="#7dd3fc" />}
          {b.mood === "upset" && <g className="steam" fill="#cbd5e1" opacity=".8"><circle cx="-14" cy="-50" r="4" /><circle cx="14" cy="-52" r="3" /></g>}
          {b.mood === "broken" && <g className="spark" stroke="#facc15" strokeWidth="2"><path d="M16,-40 l6,-6 M18,-30 l8,0 M16,-20 l6,6" /></g>}
          {b.mood === "happy" && <g className="stars" fill="#fde047"><path d="M-22,-56 l2,5 5,0 -4,3 2,5 -5,-3 -5,3 2,-5 -4,-3 5,0z" /><path d="M18,-62 l1.5,4 4,0 -3,2.4 1.5,4 -4,-2.4 -4,2.4 1.5,-4 -3,-2.4 4,0z" /></g>}
        </g>
      </g>
      {b.mood === "sleepy" && !b.interacting ? (
        <g className="dream">
          <text className="zzz2" x="10" y="-22" fill="#7c3aed" fontSize="10" fontWeight="800">z</text>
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
  switch (r.decorKey) {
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
    case "reviewlab":
      art.push(wR(0.35, 2.8, 34, 65, "#2c4a3e", { key: "qa-board", stroke: "#8a552c", strokeWidth: 3 }));
      for (let i = 0; i < 4; i++) art.push(wR(0.55 + i * 0.52, 0.78 + i * 0.52, 42, 56, i % 2 ? "#7ed3a0" : "#ffd66b", { key: `qa-check-${i}` }));
      break;
    case "workshop":
      art.push(wR(0.4, 2.4, 30, 66, "#d9a066", { key: "peg", stroke: "#8a552c", strokeWidth: 2 }));
      art.push(<path key="tools" d={`M${at(X(0.8), y0, z + 60).join(",")} v20 m14,-20 v16 m14,-16 v22`} stroke="#5b6068" strokeWidth="3" />);
      art.push(<circle key="g1" cx={at(X(2.0), y0, z + 50)[0]} cy={at(X(2.0), y0, z + 50)[1]} r="8" fill="none" stroke="#5b6068" strokeWidth="3" strokeDasharray="3 2" />);
      break;
    case "storyboard":
      art.push(wR(0.4, 2.8, 30, 66, "#c08a52", { key: "storyboard-board", stroke: "#6e4222", strokeWidth: 3 }));
      for (let i = 0; i < 4; i++) art.push(wR(0.55 + i * 0.53, 0.88 + i * 0.53, 40, 56, ["#fffaf0", "#fde68a", "#fbcfe8", "#bfdbfe"][i], { key: `story-frame-${i}` }));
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
  switch (r.decorKey) {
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
    case "storyboard":
      add(0.4, 2.1, <g key="boards">{B("board", 0.1, 1.8, 1.05, 0.5, 15, WOOD)}{[0, 1, 2].map((i) => <Block key={`frame-${i}`} x={X(0.16 + i * 0.3)} y={y0 + 1.9} w={0.2 * k} d={0.3} h={8} z={z + 16} top={i === 1 ? r.color : "#fffaf0"} left="#d6c39f" right="#a8754b" />)}</g>);
      add(2.5, 1.7, B("story-desk", 2.0, 1.4, 0.9, 0.6, 18, DARK));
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
    case "reviewlab":
      add(0.55, 2.25, <g key="qa-camera">{B("qa-desk", 0.2, 1.95, 0.8, 0.45, 16, WOOD)}{E("qa-screen", 0.58, 2.12, 19, 13, "✓")}{orb("qa-orb", 0.85, 2.05, 16)}</g>);
      add(2.6, 2.45, P("qa-crate", "crate", 2.6, 2.45));
      break;
    case "quarters":
      for (let i = 0; i < BED_COUNT; i++) {
        const col = i % BED_COLUMNS, row = Math.floor(i / BED_COLUMNS);
        const x = BED_START_X + col * BED_SPACING_X, y = BED_START_Y + row * BED_SPACING_Y;
        add(x + 0.32, y + 0.25, <g key={`bed${i}`}>
          {B(`frame${i}`, x, y, 0.42, 0.42, 7, WOOD)}
          <Block x={X(x + 0.03)} y={y0 + y + 0.03} w={0.36 * k} d={0.34} h={10} z={z} top={BOOKS[i % BOOKS.length]} left="#a8754b" right="#8b5e3c" />
          <Block x={X(x + 0.05)} y={y0 + y + 0.05} w={0.13 * k} d={0.18} h={12} z={z} top="#fffaf0" left="#e5d9c3" right="#d6c7ad" />
        </g>);
      }
      break;
    default:
      add(1.7, 1.8, <g key="utility-desk">{B("desk", 1.25, 1.55, 0.9, 0.6, 18, WOOD)}{orb("utility-orb", 1.7, 1.8, 18)}</g>);
      add(2.8, 0.5, P("utility-crate", "crate", 2.8, 0.5));
      break;
  }
  return out;
}

function RoomSign({ room }) {
  const { x0, y0, z } = place(room), [x, y] = at(x0 + room.w / 2, y0 + 0.15, z + LH + 42);
  const label = room.role || "Sleeping quarters";
  const task = room.state === "working" ? JOB[room.job_kind] || room.job_kind : null;
  const width = Math.min(128, Math.max(56, Math.max(label.length, task?.length || 0) * 4.7 + 12));
  return (
    <g className="room-sign" transform={`translate(${x},${y})`}>
      <line x1="0" y1={task ? 13 : 8} x2="0" y2="21" stroke="#573824" strokeWidth="2" />
      <rect x={-width / 2} y={task ? -13 : -8} width={width} height={task ? 26 : 16} fill="#704728" stroke="#3f2a1c" strokeWidth="1.5" />
      <text x="0" y={task ? -3 : 3} textAnchor="middle" fill="#fff0ca" fontSize="7.5" fontWeight="700">{label}</text>
      {task && <text x="0" y="8" textAnchor="middle" fill="#f3ce8b" fontSize="6.5">{task}</text>}
    </g>
  );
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
  const startJourney = (worker, room, index, direction, quarters) => {
    stopJourney(worker.name);
    const route = commuteRoute(room, index, quarters);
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
        const workers = d.workers || [];
        const rooms = workerRooms(workers);
        const quarters = makeQuarters(workers.length);
        for (const [index, worker] of workers.entries()) {
          const previous = workerStates.current.get(worker.name);
          const room = rooms[index];
          const location = worker.state === "working" ? "working" :
            worker.state === "down" ? "down" : shouldReturnToQuarters(worker) ? "sleeping" : "resting";
          if (room && !still) {
            if (location === "working" && previous !== "working") startJourney(worker, room, index, "to-office", quarters);
            else if (location === "sleeping" && previous !== undefined && previous !== "sleeping") startJourney(worker, room, index, "to-quarters", quarters);
          }
          if (worker.state === "down") stopJourney(worker.name);
          workerStates.current.set(worker.name, location);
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

  const roster = data?.workers || [];
  const rooms = workerRooms(roster);
  const quarters = makeQuarters(roster.length);
  const beds = restBeds(quarters);
  const bots = roster.map((w, wi) => {
    const r = rooms[wi];
    const m = mood(w);
    const { x0, y0, z, k } = place(r);
    const journey = journeys[w.name];
    let spot, lz = z, lift = 0, level = r.level;
    if (journey) {
      spot = [x0 + SPOTS[0][0] * k, y0 + SPOTS[0][1]];
      return { ...w, ...r, ...m, spot, position: journey.position, z, level, lift, dream: null, walking: true, inTransit: true,
        direction: journey.direction, interacting: Boolean(encounters[w.name]) };
    }
    if (w.state === "working") {
      // walk to the next spot each step, facing the way it is heading (screen x of the new spot vs the last one)
      const [sx, sy] = SPOTS[(tick + wi * 2) % SPOTS.length], [px, py] = SPOTS[(tick + wi * 2 + SPOTS.length - 1) % SPOTS.length];
      spot = [x0 + sx * k, y0 + sy];
      return { ...w, ...r, ...m, spot, z, level, lift, dream: null, walking, flip: (sx * k - sy) < (px * k - py), interacting: Boolean(encounters[w.name]) };
    }
    if (shouldReturnToQuarters(w)) {
      const i = wi % beds.length;
      spot = beds[i];
      lz = 0;
      lift = (i % 2) * 2;
      return { ...w, ...r, ...m, spot, z: lz, level: 0, lift, dream: dreamOf(w), interacting: Boolean(encounters[w.name]) };
    }
    const [sx, sy] = SPOTS[wi % SPOTS.length];
    spot = [x0 + sx * k, y0 + sy];
    return { ...w, ...r, ...m, spot, z: lz, level, lift, dream: null, interacting: Boolean(encounters[w.name]) };
  });

  const active = bots.filter((b) => BUSY.includes(b.mood));
  const busyRooms = new Set(active.map((b) => b.name));
  const bot = (b) => ({ d: b.position ? b.position[1] : b.spot[0] + b.spot[1] + 0.05, el: <Bot key={b.name} b={b} onHover={setHover} /> });
  const workerRows = Math.max(1, Math.ceil(roster.length / ROOM_COLUMNS));
  const paths = pathTiles(workerRows);
  const travelers = bots.filter((b) => b.inTransit).sort((a, b) => a.position[1] - b.position[1]);
  const houses = [...rooms, quarters].sort((a, b) => (a.x + a.y) - (b.x + b.y));
  const groundDepth = workerRows * ROOM_SPACING + 6;
  const renderHouse = (room) => {
    const resident = room.workerName && bots.find((b) => b.name === room.workerName && !b.inTransit);
    const busy = room.workerName ? busyRooms.has(room.workerName) : false;
    const props = furniture(room, busy).sort((a, b) => a.d - b.d);
    return (
      <g key={room.key}>
        <Roof r={room} />
        <Shell r={room} busy={busy} leftOpen />
        {props.map((p) => p.el)}
        <RoomSign room={room} />
        {resident && bot(resident).el}
      </g>
    );
  };

  const hb = bots.find((b) => b.name === hover);
  const tip = hb && (() => {
    const [a, b] = hb.position || at(hb.spot[0], hb.spot[1], hb.z);
    const l1 = hb.role;
    const activity = hb.inTransit ? `walking to ${hb.direction === "to-office" ? "their workroom" : "the quarters"}` : hb.say;
    const l2 = [activity, hb.job_target?.replace(/^P-\d{4}-\d{2}-/, "P-"), hb.dream].filter(Boolean).join(" · ");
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
        <svg viewBox="0 0 1180 810" role="group" aria-label={`Isometric production village: ${rooms.length} dedicated worker huts, ${active.length} workers active, ${data?.jobs?.queued || 0} jobs queued, ${data?.jobs?.dead || 0} need attention.`}>
          <rect className="village-backdrop" x="0" y="0" width="1180" height="810" />
          <ellipse cx="590" cy="786" rx="500" ry="19" fill="rgba(0,0,0,.32)" />
          <Block x={-1} y={-1} w={ROOM_COLUMNS * ROOM_SPACING + 2} d={groundDepth} h={SLAB} z={-SLAB}
            top="#56b849" left="#9b653b" right="#6e482c" className="village-island" />
          {paths.map((tile, index) => (
            <Block key={tile.key} x={tile.x} y={tile.y} w={0.65} d={0.65} h={3} top={index % 4 === 0 ? "#d29a55" : "#c28646"}
              left="#986038" right="#82512f" className="village-path" />
          ))}
          {treePositions(quarters).map(([x, y]) => <Tree key={`${x}-${y}`} x={x} y={y} />)}
          {houses.map(renderHouse)}
          {travelers.map((b) => bot(b).el)}
          {tip}
        </svg>
      </div>
    </section>
  );
}
