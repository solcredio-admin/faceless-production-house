"use client";
import { useEffect, useRef, useState } from "react";
import { shouldReturnToQuarters } from "../../lib/worker-room.mjs";
import WorkflowCanvas from "./WorkflowCanvas";

// Open-air isometric town. Workers stay at their assigned stations until their idle timer expires.
const TW = 46, TH = 17, OX = 1095, OY = 190, SLAB = 20, D = 3.6;
const iso = (x, y) => [(x - y) * TW / 2 + OX, (x + y) * TH / 2 + OY];
const at = (x, y, h = 0) => { const [a, b] = iso(x, y); return [a, b - h]; };
const poly = (pts) => pts.map((q) => q.join(",")).join(" ");
const faceY = (yp, xa, xb, h0, h1) => poly([at(xa, yp, h0), at(xb, yp, h0), at(xb, yp, h1), at(xa, yp, h1)]);
const screenDirection = (from, to) => {
  const dx = to[0] - from[0], dy = to[1] - from[1];
  return Math.abs(dx) > Math.abs(dy) ? (dx > 0 ? "right" : "left") : (dy > 0 ? "down" : "up");
};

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

const ROOM_COLUMNS = 4, ROOM_SPACING = 7.8, ROOM_WIDTH = 3.6, BED_COLUMNS = 5;
const BED_COUNT = 20, BED_START_X = 0.15, BED_START_Y = 0.1, BED_SPACING_X = 0.58, BED_SPACING_Y = 0.76;
const LOT_FILLS = ["#f1dfbd", "#e5e8d0", "#e8e1c9", "#e5e3ee", "#dce9d5"];
const ROOM_FLOORS = {
  library: "#ad7951", study: "#b78357", office: "#c1935e", observatory: "#8f7353",
  writers: "#b27b4f", atelier: "#bd8a58", storyboard: "#ad8059", den: "#bb9366",
  screening: "#80604a", post: "#b57f50", archive: "#93785b", workshop: "#8d8070",
  reviewlab: "#a77a54", utility: "#b98755",
};
const ROOM_WALLS = {
  library: ["#bd966f", "#906c50"], study: ["#d3d9d4", "#9aa9a5"], office: ["#d4a36a", "#9d704d"],
  observatory: ["#303a59", "#202941"], writers: ["#d8c49a", "#aa8960"], atelier: ["#e1bc80", "#b68758"],
  storyboard: ["#b6d3db", "#7899a8"], den: ["#a9d8d1", "#71aaa2"], screening: ["#282a3c", "#171a29"],
  post: ["#d5a878", "#a57954"], archive: ["#b1aa9c", "#7d776d"], workshop: ["#7d7e82", "#53565a"],
  reviewlab: ["#d1d6dc", "#929da9"], utility: ["#d6bd98", "#a28769"],
};
const VILLAGE_PATH_X = ((ROOM_COLUMNS - 1) * ROOM_SPACING + ROOM_WIDTH) / 2;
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
// No two rooms line up: offsets cycle through five values per axis (period 5 vs 4 columns), so any two rooms sharing a row
// or a column differ by at least a fifth of the range on x, depth and width.
// Bounds keep every room clear of the paths (row path at +7.3, centre path between columns 1 and 2).
export function scatter(index, column, row) {
  const f = (step) => ((index + 1) * step) % 1;
  return { x: column * ROOM_SPACING - 1.0 + f(0.4) * 1.6, y: row * ROOM_SPACING + f(0.6) * 2.2, w: ROOM_WIDTH - 0.6 + f(0.8) * 1.0 };
}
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
      ...scatter(index, column, row),
      floor: ROOM_FLOORS[decorKey] || LOT_FILLS[index % LOT_FILLS.length],
    };
  });
}
function makeQuarters(workerCount) {
  const rows = Math.max(1, Math.ceil(workerCount / ROOM_COLUMNS));
  return { key: "quarters", role: "Sleeping quarters", decorKey: "quarters", x: VILLAGE_PATH_X - 2.8, y: rows * ROOM_SPACING, w: 5.6, level: 0, floor: "#e5e8d0" };
}
function restBeds(quarters) {
  const { x0, k } = place(quarters);
  return Array.from({ length: BED_COUNT }, (_, i) => {
    const col = i % BED_COLUMNS, row = Math.floor(i / BED_COLUMNS);
    return [x0 + (BED_START_X + 0.14 + col * BED_SPACING_X) * k, quarters.y + BED_START_Y + 0.15 + row * BED_SPACING_Y];
  });
}

// Grid cells are laid out in screen space, then projected back onto the isometric floor.
const GRID_CELL_PX = 18, GRID_PATH = [[2, 2], [3, 2], [4, 2], [4, 3], [4, 4], [3, 4], [2, 4], [2, 3]];
const SPOTS = GRID_PATH.map(([column, row]) => {
  const sx = (column - 3) * GRID_CELL_PX, sy = (row - 3) * GRID_CELL_PX;
  return [
    1.8 + (sx / (TW / 2) + sy / (TH / 2)) / 2,
    1.8 + (sy / (TH / 2) - sx / (TW / 2)) / 2,
  ];
});
const commuteRoute = (room, bedIndex, quarters) => {
  const beds = restBeds(quarters), [bedX, bedY] = beds[bedIndex % beds.length], { x0, y0, k } = place(room);
  const [spotX, spotY] = SPOTS[bedIndex % SPOTS.length];
  const pathRows = Array.from({ length: Math.ceil(quarters.y / ROOM_SPACING) }, (_, i) => (i + 1) * ROOM_SPACING - 0.5)
    .filter((y) => y >= y0 + D + 0.1 && y < quarters.y - 0.5).sort((a, b) => b - a);
  return [
    at(bedX, bedY),
    at(bedX, quarters.y - 0.5),
    at(VILLAGE_PATH_X, quarters.y - 0.5),
    ...pathRows.map((y) => at(VILLAGE_PATH_X, y)),
    at(x0 + room.w / 2, y0 + D + 0.2),
    at(x0 + spotX * k, y0 + spotY),
  ];
};
const BUSY = ["focused", "intense", "stressed"];
const pathTiles = (workerRows) => [
  ...Array.from({ length: workerRows }, (_, row) => (row + 1) * ROOM_SPACING - 0.5)
    .flatMap((y, row) => Array.from({ length: Math.ceil((ROOM_COLUMNS * ROOM_SPACING + 2) / 0.65) }, (_, i) => ({ x: -0.5 + i * 0.65, y, key: `h${row}-${i}` }))),
  ...Array.from({ length: Math.ceil((workerRows * ROOM_SPACING + D + 4) / 0.65) }, (_, i) => ({ x: VILLAGE_PATH_X, y: -0.5 + i * 0.65, key: `v${i}` })),
];
const treePositions = (quarters) => [
  [-1.4, 1.6], [ROOM_COLUMNS * ROOM_SPACING + 1.4, 1.6],
  [-1.4, quarters.y - ROOM_SPACING + 1.6], [ROOM_COLUMNS * ROOM_SPACING + 1.4, quarters.y - ROOM_SPACING + 1.6],
  [quarters.x - 1.5, quarters.y + 2], [quarters.x + quarters.w + 1.5, quarters.y + 2],
];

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
    <g transform={`translate(${cx},${cy})`}>
      <rect x="-10" y="-20" width="20" height="21" rx="4" fill="#b8733f" /><rect x="-10" y="-14" width="20" height="3" fill="#7c4a24" />
      <rect x="-10" y="-6" width="20" height="3" fill="#7c4a24" /><ellipse cx="0" cy="-20" rx="10" ry="4" fill="#d08a50" stroke="#7c4a24" strokeWidth="1.5" /></g>);
  if (kind === "crate") return <Block x={x - 0.3} y={y - 0.3} w={0.6} d={0.6} h={18} z={z} top="#d9a066" left="#b8733f" right="#9a5c2e" />;
  if (kind === "plant") return (
    <g transform={`translate(${cx},${cy})`}>
      <path d="M-7,-10 h14 l-3,12 h-8z" fill="#c97b4a" /><circle cx="-5" cy="-17" r="6" fill="#3f9f5a" /><circle cx="4" cy="-20" r="7" fill="#4fb46a" /><circle cx="0" cy="-27" r="5" fill="#5cc477" /></g>);
  if (kind === "lamp") return (
    <g transform={`translate(${cx},${cy})`}>
      <ellipse cx="0" cy="0" rx="8" ry="3" fill="#7d583b" />
      <path d="M0,-2 V-32 M-8,-32 H8 L5,-42 H-5Z" fill="#d79c42" stroke="#80552f" strokeWidth="1.5" />
      <path d="M-4,-35 H4" stroke="#fff1b3" strokeWidth="2" />
    </g>);
  if (kind === "books") return (
    <g>
      <Block x={x - 0.24} y={y - 0.2} w={0.42} d={0.35} h={5} z={z} top="#d4ae68" left="#9b4b42" right="#713b37" />
      <Block x={x - 0.18} y={y - 0.16} w={0.42} d={0.35} h={10} z={z + 5} top="#568b8c" left="#3c5960" right="#334950" />
      <Block x={x - 0.12} y={y - 0.12} w={0.42} d={0.35} h={5} z={z + 15} top="#d6b57c" left="#805c3c" right="#64462f" />
    </g>);
  return null;
}

function Tree({ x, y }) {
  return (
    <g className="village-tree">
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
  const ink = m === "broken" || m === "upset" ? "#ff7185" : "#7df9ff";
  const red = "#ff7185";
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
  return <g className="led-face" fill={ink}>{eyes}{mouth}</g>;
}

// A role-colored isometric cube with an expressive LED face.
function Bot({ b, onHover }) {
  const [x, y] = b.position || at(b.spot[0], b.spot[1], b.z);
  const facing = b.facing || "down";
  const scale = b.mood === "sleepy" ? 0.55 : 1.3;
  const leftFace = facing === "left" || facing === "up";
  const arrows = {
    up: "M0,-62 V-47 M-5,-53 L0,-47 L5,-53",
    down: "M0,-43 V-58 M-5,-53 L0,-58 L5,-53",
    left: "M-13,-52 H1 M-4,-57 L1,-52 L-4,-47",
    right: "M13,-52 H-1 M4,-57 L-1,-52 L4,-47",
  };
  return (
    <g className={`bot2 m-${b.mood}${b.walking ? " moving" : ""}${b.inTransit ? " in-transit" : ""}${b.interacting ? " interacting" : ""}`} style={{ transform: `translate(${x}px, ${y}px)` }} tabIndex={0} role="img"
       aria-label={`${b.role}: ${b.interacting ? "greeting another worker" : b.say}${b.dream ? ` (${b.dream})` : ""}${b.job_target ? ` (${b.job_target})` : ""}`}
       onMouseEnter={() => onHover(b.name)} onMouseLeave={() => onHover(null)} onFocus={() => onHover(b.name)} onBlur={() => onHover(null)}>
      <g transform={`scale(${scale})`}>
        <rect x="-32" y="-72" width="64" height="78" fill="transparent" />
        <g>
          <g className="sprite">
            <path className="foot l" d="M-19,-5 L-10,-10 L-4,-7 L-13,-2Z" fill="#556469" stroke="#27353a" strokeWidth="1.5" />
            <path className="foot r" d="M2,-5 L11,-11 L18,-7 L9,-1Z" fill="#68777b" stroke="#27353a" strokeWidth="1.5" />
            <path d="M-26,-51 Q-26,-53 -23,-55 L-2,-65 Q0,-66 2,-65 L24,-55 Q27,-53 27,-51 L2,-38 Q0,-37 -2,-38Z"
              fill="#f1f3e9" stroke="#27353a" strokeWidth="1.8" />
            <path d="M-26,-51 L-2,-38 Q0,-37 0,-34 V-8 Q0,-5 -3,-6 L-23,-16 Q-26,-18 -26,-21 V-48 Q-26,-50 -26,-51Z"
              fill="#c9d3d2" stroke="#27353a" strokeWidth="1.8" />
            <path d="M0,-37 L24,-51 Q27,-52 27,-49 V-21 Q27,-18 24,-16 L3,-6 Q0,-5 0,-8Z"
              fill="#9eadaf" stroke="#27353a" strokeWidth="1.8" />
            {leftFace ? (
              <>
                <path className="led-screen" d="M-22,-44 Q-22,-46 -20,-45 L-5,-37 Q-4,-36 -4,-34 V-20 Q-4,-18 -6,-19 L-20,-26 Q-22,-27 -22,-29Z"
                  fill="#10232a" stroke="#33494d" strokeWidth="1.2" />
                <g transform="matrix(1,0.5,0,1,-13,-32)"><Face m={b.mood} /></g>
              </>
            ) : (
              <>
                <path className="led-screen" d="M4,-36 L20,-45 Q22,-46 22,-44 V-29 Q22,-27 20,-26 L5,-18 Q3,-17 3,-20 V-34 Q3,-35 4,-36Z"
                  fill="#10232a" stroke="#33494d" strokeWidth="1.2" />
                <g transform="matrix(1,-0.5,0,1,13,-32)"><Face m={b.mood} /></g>
              </>
            )}
            <path d={arrows[facing]} fill="none" stroke="#52605f" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round" />
            <circle className="led" cx="0" cy="-60" r="2.5" fill={b.mood === "broken" ? "#ff7185" : b.color} />
          </g>
        </g>
        {b.mood === "sleepy" && !b.interacting ? (
          <g className="dream">
            <text className="zzz2" x="10" y="-22" fill="#7c3aed" fontSize="10" fontWeight="800">z</text>
          </g>
        ) : (
          <g className="bubble" transform="translate(22,-72)">
            <rect x="-4" y="-17" width="28" height="22" rx="9" fill="#fffaf0" stroke="#e4e4e2" />
            <text x="10" y="0" textAnchor="middle" fontSize="14">{b.interacting ? "👋" : b.face}</text>
          </g>
        )}
      </g>
    </g>
  );
}

function Lot({ r, busy }) {
  const { x0, y0, z } = place(r);
  const quad = (x, y, w, d) => poly([at(x, y, z), at(x + w, y, z), at(x + w, y + d, z), at(x, y + d, z)]);
  return (
    <g>
      <polygon points={quad(x0, y0, r.w, D)} fill={r.floor} stroke={busy ? r.color : "#a8754b"} strokeWidth={busy ? 3 : 1.5} />
      {Array.from({ length: 8 }, (_, i) => {
        const y = y0 + (i + 1) * D / 8;
        const [x1, y1] = at(x0 + 0.08, y, z + 0.5), [x2, y2] = at(x0 + r.w - 0.08, y, z + 0.5);
        return <line key={`plank-${i}`} x1={x1} y1={y1} x2={x2} y2={y2}
          stroke={i % 2 ? "#704a32" : "#f1d3a6"} strokeOpacity=".3" strokeWidth="1" />;
      })}
      <polygon points={quad(x0 + 0.12, y0 + 0.12, r.w - 0.24, D - 0.24)} fill="none" stroke="#f8dfb8" strokeOpacity=".55" strokeWidth="1.5" />
      <polygon points={poly([at(x0 + 1.28, y0 + 2.45, z + 1), at(x0 + 2.32, y0 + 2.45, z + 1),
        at(x0 + 2.32, y0 + 3.08, z + 1), at(x0 + 1.28, y0 + 3.08, z + 1)])}
        fill="#4d796c" stroke="#d7c393" strokeWidth="1.5" />
      <polygon points={poly([at(x0 + 1.45, y0 + 2.56, z + 1.2), at(x0 + 2.15, y0 + 2.56, z + 1.2),
        at(x0 + 2.15, y0 + 2.97, z + 1.2), at(x0 + 1.45, y0 + 2.97, z + 1.2)])}
        fill="none" stroke="#d9c99c" strokeOpacity=".75" strokeWidth="1" />
    </g>
  );
}

function RoomShell({ room }) {
  const { x0, y0, z } = place(room), height = 58;
  const [back, side] = ROOM_WALLS[room.decorKey] || ROOM_WALLS.utility;
  const wallX = poly([at(x0, y0, z), at(x0, y0 + D, z), at(x0, y0 + D, z + height), at(x0, y0, z + height)]);
  const wallY = poly([at(x0, y0, z), at(x0 + room.w, y0, z), at(x0 + room.w, y0, z + height), at(x0, y0, z + height)]);
  const window = poly([at(x0 + 0.45, y0, z + 24), at(x0 + 1.45, y0, z + 24),
    at(x0 + 1.45, y0, z + 48), at(x0 + 0.45, y0, z + 48)]);
  const poster = poly([at(x0, y0 + 0.65, z + 22), at(x0, y0 + 1.25, z + 22),
    at(x0, y0 + 1.25, z + 45), at(x0, y0 + 0.65, z + 45)]);
  const [wx1, wy1] = at(x0 + 0.95, y0, z + 24), [wx2, wy2] = at(x0 + 0.95, y0, z + 48);
  const [wx3, wy3] = at(x0 + 0.45, y0, z + 36), [wx4, wy4] = at(x0 + 1.45, y0, z + 36);
  return (
    <g className="room-shell">
      <polygon points={wallX} fill={side} stroke="#493a32" strokeWidth="2" />
      <polygon points={wallY} fill={back} stroke="#493a32" strokeWidth="2" />
      <polygon points={poly([at(x0, y0 + D, z + 4), at(x0, y0, z + 4), at(x0, y0, z), at(x0, y0 + D, z)])}
        fill="#674a37" />
      <polygon points={poly([at(x0, y0, z + 4), at(x0 + room.w, y0, z + 4),
        at(x0 + room.w, y0, z), at(x0, y0, z)])} fill="#806047" />
      <polygon points={window} fill="#8bd3eb" stroke="#f4ead8" strokeWidth="4" />
      <path d={`M${wx1},${wy1} L${wx2},${wy2} M${wx3},${wy3} L${wx4},${wy4}`}
        stroke="#f4ead8" strokeWidth="2" />
      <polygon points={poster} fill="#f3d9a9" stroke="#674a37" strokeWidth="2" />
      <circle cx={at(x0, y0 + 0.95, z + 34)[0]} cy={at(x0, y0 + 0.95, z + 34)[1]} r="6" fill={room.color} />
      <path d={`M${at(x0, y0 + 0.95, z + 34)[0] - 8},${at(x0, y0 + 0.95, z + 34)[1] + 8} h16`}
        stroke="#674a37" strokeWidth="2" />
    </g>
  );
}

// Task props for each open-air station, ordered by depth.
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
      add(0.5, 0.7, P("study-books", "books", 0.5, 0.7));
      add(3.0, 0.5, P("study-lamp", "lamp", 3.0, 0.5));
      break;
    case "office":
      add(0.4, 2.0, P("pl", "plant", 0.35, 2.0));
      add(2.4, 1.6, <g key="dk">{B("d", 1.8, 1.3, 1.3, 0.7, 20, DARK)}{E("c", 2.2, 1.65, 20, 15, "🎬")}{orb("o", 2.85, 1.55, 20)}</g>);
      add(2.6, 2.4, B("ch", 2.35, 2.05, 0.4, 0.35, 12, RED));
      add(0.5, 0.45, P("office-books", "books", 0.5, 0.45));
      add(3.0, 2.7, P("office-lamp", "lamp", 3.0, 2.7));
      break;
    case "observatory":
      add(2.7, 0.6, (() => { const [a, b] = at(X(2.7), y0 + 0.6, z); return (
        <g key="tel" transform={`translate(${a},${b})`}><path d="M0,-30 l-9,30 M0,-30 l9,30 M0,-30 l0,30" stroke="#f1e4d0" strokeWidth="2" />
          <rect x="-26" y="-50" width="40" height="11" rx="5" transform="rotate(-28)" fill="#2b4c7e" stroke="#c9a227" strokeWidth="2" /></g>); })());
      add(2.5, 1.7, <g key="tb">{B("d", 2.05, 1.4, 0.9, 0.7, 16, WOOD)}{orb("o", 2.5, 1.75, 16)}</g>);
      add(0.5, 2.8, P("observatory-plant", "plant", 0.5, 2.8));
      add(0.5, 0.5, P("observatory-books", "books", 0.5, 0.5));
      break;
    case "writers":
      add(0.35, 2.1, (() => { const [a, b] = at(X(0.35), y0 + 2.0, z); return (
        <g key="mic" transform={`translate(${a},${b})`}><ellipse cx="0" cy="0" rx="8" ry="3" fill="#3b2a20" /><rect x="-1.2" y="-40" width="2.4" height="40" fill="#3b2a20" />
          <rect x="-4" y="-50" width="8" height="12" rx="4" fill={busy ? r.color : "#5b6068"} /></g>); })());
      add(2.5, 1.6, <g key="dk">{B("d", 1.9, 1.3, 1.2, 0.65, 18, WOOD)}{orb("o", 2.85, 1.55, 18)}</g>);
      add(3.0, 0.45, P("b", "barrel", 3.0, 0.45));
      add(0.55, 0.55, P("writer-books", "books", 0.55, 0.55));
      add(3.0, 2.8, P("writer-lamp", "lamp", 3.0, 2.8));
      break;
    case "atelier":
      add(0.3, 2.2, <g key="paint">{B("ps", 0.05, 1.8, 0.45, 0.8, 22, WOOD)}{["#d9483b", "#2b6f8a", "#c9a227"].map((c, i) => { const [a, b] = at(X(0.27), y0 + 1.95 + i * 0.25, z + 22); return <circle key={c} cx={a} cy={b - 3} r="3.5" fill={c} />; })}</g>);
      add(2.5, 1.7, (() => { const [a, b] = at(X(2.5), y0 + 1.6, z); return (
        <g key="easel" transform={`translate(${a},${b})`}><path d="M-12,0 l10,-50 M12,0 l-10,-50 M0,0 l0,-46" stroke="#8a552c" strokeWidth="3" />
          <rect x="-15" y="-48" width="30" height="24" fill={busy ? r.color : "#fffaf0"} stroke="#c9a227" strokeWidth="2" className={busy ? "screen on" : "screen"} /></g>); })());
      add(2.95, 0.45, P("pl", "plant", 2.95, 0.45));
      add(0.6, 0.55, P("atelier-paints", "books", 0.6, 0.55));
      add(0.5, 2.85, P("atelier-lamp", "lamp", 0.5, 2.85));
      break;
    case "storyboard":
      add(0.4, 2.1, <g key="boards">{B("board", 0.1, 1.8, 1.05, 0.5, 15, WOOD)}{[0, 1, 2].map((i) => <Block key={`frame-${i}`} x={X(0.16 + i * 0.3)} y={y0 + 1.9} w={0.2 * k} d={0.3} h={8} z={z + 16} top={i === 1 ? r.color : "#fffaf0"} left="#d6c39f" right="#a8754b" />)}</g>);
      add(2.5, 1.7, B("story-desk", 2.0, 1.4, 0.9, 0.6, 18, DARK));
      add(0.55, 0.5, P("story-books", "books", 0.55, 0.5));
      add(3.0, 0.6, P("story-lamp", "lamp", 3.0, 0.6));
      break;
    case "den":
      add(0.4, 2.2, (() => { const [a, b] = at(X(0.45), y0 + 2.1, z); return <ellipse key="bean" cx={a} cy={b - 6} rx="16" ry="10" fill="#fb923c" opacity=".85" />; })());
      add(2.5, 1.6, <g key="lt">{B("l", 1.95, 1.3, 1.1, 0.7, 20, DARK)}<polygon points={poly([at(X(2.05), y0 + 1.38, z + 20), at(X(2.95), y0 + 1.38, z + 20), at(X(2.95), y0 + 1.92, z + 20), at(X(2.05), y0 + 1.92, z + 20)])} fill={busy ? "#fff7d6" : "#9a9aa8"} className={busy ? "screen on" : "screen"} /></g>);
      add(0.5, 0.5, P("den-plant", "plant", 0.5, 0.5));
      add(3.0, 2.7, P("den-lamp", "lamp", 3.0, 2.7));
      break;
    case "screening":
      for (const [i, sx] of [0.4, 1.0, 1.6].entries()) add(sx + 0.2, 2.9, B(`seat${i}`, sx, 2.65, 0.45, 0.4, 12, RED));
      add(2.7, 2.0, <g key="proj">{B("ps", 2.5, 1.8, 0.45, 0.45, 22, STEEL)}{E("pj", 2.72, 2.02, 24, 16, "📽️")}</g>);
      add(0.35, 0.45, P("screening-poster", "books", 0.35, 0.45));
      add(3.0, 0.5, P("screening-lamp", "lamp", 3.0, 0.5));
      break;
    case "post":
      add(0.35, 2.2, <g key="parcels">{B("p1", 0.08, 1.8, 0.5, 0.5, 14, { top: "#d9a066", left: "#b8733f", right: "#9a5c2e" })}{B("p2", 0.12, 1.85, 0.4, 0.4, 26, { top: "#e3b57a", left: "#c48a4f", right: "#a86f3a" })}</g>);
      add(2.5, 1.6, <g key="sort">{B("d", 1.9, 1.3, 1.2, 0.65, 18, WOOD)}{E("mb", 2.3, 1.62, 18, 15, "📮")}{orb("o", 2.85, 1.55, 18)}</g>);
      add(0.5, 0.55, P("post-books", "books", 0.5, 0.55));
      add(3.0, 2.8, P("post-lamp", "lamp", 3.0, 2.8));
      break;
    case "archive":
      for (const [i, sx] of [0.3, 1.0, 1.7].entries()) add(sx + 0.3, 0.3, <g key={`fc${i}`}>{B(`f${i}`, sx, 0.05, 0.55, 0.42, 46, STEEL)}{[12, 26, 40].map((h) => <polygon key={h} points={faceY(y0 + 0.47, X(sx) + 0.12, X(sx) + 0.32, z + h - 3, z + h)} fill="#3b4252" />)}</g>);
      add(2.5, 1.7, <g key="cat">{B("d", 2.0, 1.4, 1.0, 0.6, 16, WOOD)}{orb("o", 2.5, 1.7, 16)}</g>);
      add(0.5, 2.8, P("archive-crate", "crate", 0.5, 2.8));
      add(3.0, 2.8, P("archive-lamp", "lamp", 3.0, 2.8));
      break;
    case "workshop":
      add(0.4, 2.2, B("anvil", 0.15, 1.95, 0.5, 0.4, 16, STEEL));
      add(2.3, 1.5, B("w", 1.7, 1.2, 1.4, 0.6, 20, STEEL));
      add(2.9, 2.9, P("c", "crate", 2.9, 2.9));
      add(0.5, 0.5, P("workshop-books", "books", 0.5, 0.5));
      add(3.0, 0.5, P("workshop-lamp", "lamp", 3.0, 0.5));
      break;
    case "reviewlab":
      add(0.55, 2.25, <g key="qa-camera">{B("qa-desk", 0.2, 1.95, 0.8, 0.45, 16, WOOD)}{E("qa-screen", 0.58, 2.12, 19, 13, "✓")}{orb("qa-orb", 0.85, 2.05, 16)}</g>);
      add(2.6, 2.45, P("qa-crate", "crate", 2.6, 2.45));
      add(0.5, 0.5, P("qa-books", "books", 0.5, 0.5));
      add(3.0, 0.6, P("qa-lamp", "lamp", 3.0, 0.6));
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
  const { x0, y0, z } = place(room), [x, y] = at(x0 + room.w / 2, y0 + 0.15, z + 82);
  const label = room.role || "Sleeping quarters";
  const task = room.state === "working" ? JOB[room.job_kind] || room.job_kind : null;
  const width = Math.min(190, Math.max(72, Math.max(label.length, task?.length || 0) * 7.4 + 16));
  return (
    <g className="room-sign" transform={`translate(${x},${y})`}>
      <line x1="0" y1={task ? 14 : 9} x2="0" y2="65" stroke="#573824" strokeWidth="2" />
      <rect x={-width / 2} y={task ? -15 : -10} width={width} height={task ? 30 : 20} fill="#704728" stroke="#3f2a1c" strokeWidth="1.5" />
      <text x="0" y={task ? -4 : 4} textAnchor="middle" fill="#fff0ca" fontSize="12" fontWeight="700">{label}</text>
      {task && <text x="0" y="9" textAnchor="middle" fill="#f3ce8b" fontSize="10.5">{task}</text>}
    </g>
  );
}

export default function Office() {
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);
  const [viewMode, setViewMode] = useState("workflow");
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
    updateJourney(worker.name, { position: points[0], direction, facing: screenDirection(points[0], points[1] || points[0]) });
    const timers = [];
    const stagger = (index % 4) * 220;
    points.slice(1).forEach((position, step) => {
      timers.push(setTimeout(() => {
        updateJourney(worker.name, { ...journeyRef.current[worker.name], position, facing: screenDirection(points[step], position) });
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
        direction: journey.direction, facing: journey.facing, interacting: Boolean(encounters[w.name]) };
    }
    if (shouldReturnToQuarters(w)) {
      const i = wi % beds.length;
      spot = beds[i];
      lz = 0;
      lift = (i % 2) * 2;
      return { ...w, ...r, ...m, spot, z: lz, level: 0, lift, facing: "down", dream: dreamOf(w), interacting: Boolean(encounters[w.name]) };
    }
    if (w.state !== "down") {
      // Roam the room perimeter on a screen-aligned grid while staying clear of furniture.
      const [sx, sy] = SPOTS[(tick + wi * 2) % SPOTS.length], [px, py] = SPOTS[(tick + wi * 2 + SPOTS.length - 1) % SPOTS.length];
      spot = [x0 + sx * k, y0 + sy];
      const facing = screenDirection(at(x0 + px * k, y0 + py), at(x0 + sx * k, y0 + sy));
      return { ...w, ...r, ...m, spot, z, level, lift, dream: null, walking, facing, interacting: Boolean(encounters[w.name]) };
    }
    spot = [x0 + SPOTS[wi % SPOTS.length][0] * k, y0 + SPOTS[wi % SPOTS.length][1]];
    return { ...w, ...r, ...m, spot, z: lz, level, lift, facing: "down", dream: null, interacting: Boolean(encounters[w.name]) };
  });

  const active = bots.filter((b) => BUSY.includes(b.mood));
  const busyRooms = new Set(active.map((b) => b.name));
  const bot = (b) => ({ d: b.position ? b.position[1] : b.spot[0] + b.spot[1] + 0.05, el: <Bot key={b.name} b={b} onHover={setHover} /> });
  const workerRows = Math.max(1, Math.ceil(roster.length / ROOM_COLUMNS));
  const paths = pathTiles(workerRows);
  const travelers = bots.filter((b) => b.inTransit).sort((a, b) => a.position[1] - b.position[1]);
  const houses = [...rooms, quarters].sort((a, b) => (a.x + a.y) - (b.x + b.y));
  const groundDepth = workerRows * ROOM_SPACING + D + 2;
  const renderHouse = (room) => {
    const resident = room.workerName && bots.find((b) => b.name === room.workerName && !b.inTransit);
    const busy = room.workerName ? busyRooms.has(room.workerName) : false;
    const props = furniture(room, busy).sort((a, b) => a.d - b.d);
    return (
      <g key={room.key}>
        <Lot r={room} busy={busy} />
        <RoomShell room={room} />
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
      {viewMode === "workflow" ? (
        <WorkflowCanvas workers={roster} jobs={data?.jobs || {}} queuedByKind={data?.queued_by_kind || {}} />
      ) : (
        <div className="floor2">
          <svg viewBox="0 0 1900 950" role="group" aria-label={`Isometric production village: ${rooms.length} dedicated worker stations, ${active.length} workers active, ${data?.jobs?.queued || 0} jobs queued, ${data?.jobs?.dead || 0} need attention.`}>
            <rect className="village-backdrop" x="0" y="0" width="1900" height="950" />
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
      )}
      <div className="office-view-footer">
        <div className="office-view-toggle" role="group" aria-label="Dashboard view">
          <button type="button" aria-pressed={viewMode === "workflow"} onClick={() => setViewMode("workflow")}>Automation</button>
          <button type="button" aria-pressed={viewMode === "town"} onClick={() => setViewMode("town")}>Worker town</button>
        </div>
      </div>
    </section>
  );
}
