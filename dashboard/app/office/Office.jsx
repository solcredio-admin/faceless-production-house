"use client";
import { useEffect, useMemo, useRef, useState } from "react";
import { shouldReturnToQuarters } from "../../lib/worker-room.mjs";
import { buildTown, hash, key, neighbors, stepBots } from "../../lib/town.mjs";
import { DizzyStars, Face } from "./faces";
import { Asset, at, Block, poly, Shore, Texture } from "./scenery";
import { useWeather, Weather } from "./weather";
import { Prop, roomTheme } from "./rooms";
import WorkflowCanvas from "./WorkflowCanvas";
import dynamic from "next/dynamic";
import { useWorld } from "../world/store";
const World3D = dynamic(() => import("../world/World3D"), { ssr: false });
// WebGL town unless the browser has no WebGL or the URL asks for ?classic.
const canGL = () => { try { return !new URLSearchParams(location.search).has("classic") && !!document.createElement("canvas").getContext("webgl2"); } catch { return false; } };
import sw from "./bot/sw.png";
import swAccent from "./bot/sw-accent.png";
import se from "./bot/se.png";
import seAccent from "./bot/se-accent.png";
import ne from "./bot/ne.png";
import neAccent from "./bot/ne-accent.png";
import nw from "./bot/nw.png";
import nwAccent from "./bot/nw-accent.png";

// Isometric block village: a sleeping hall in the middle, one room or grove per worker, boardwalks between them.
// Heights are in pixels above ground; the landscape sits one level (LV) below the lowest floor.
const LV = 14, SLAB = 18, WALL = 20, STEP_MS = 420, BASE = -LV - SLAB;
const center = (x, y, z) => at(x + 0.5, y + 0.5, z * LV);
const WOOD = { top: "#b97a45", left: "#8a552c", right: "#6e4222" };

const ROOM_LABELS = {
  research: "Research Cabin", topic_qa: "Fact-check Studio", script: "Script Studio", storyboard: "Storyboard Studio",
  archiver: "Archive Cabin", assets: "Footage Atelier", animate: "Animation Studio",
  "tts+subtitles": "Voice & Caption Booth", playback_check: "Screening Room", render: "Editing Studio",
  "schedule+publish+verify": "Publishing Office", start_production: "Production Office",
  "analytics+portfolio": "Analytics House", "video_qa+metadata+bot_review": "Quality Lab",
  "watchdog+report": "Operations Watch", noop: "Utility Hut", sleep: "Utility Hut", fail: "Retry Workshop",
};
const roomLabel = (kind = "") => ROOM_LABELS[kind] || kind.split("+").map((part) => part.replaceAll("_", " ")).join(" & ") || "Worker Hut";
// Every worker gets its own accent: golden-angle hues, the first one being the orange of the art.
const ART_HUE = 32;
const theme = (i) => { const hue = Math.round(ART_HUE + i * 137.5) % 360; return { hue, color: `hsl(${hue} 92% 54%)` }; };

const BUSY = ["excited", "focused", "intense", "stressed", "dizzy"];

const JOB = {
  research: "researching", topic_qa: "checking topics", start_production: "starting a video", script: "writing a script",
  storyboard: "storyboarding", tts: "recording narration", subtitles: "timing subtitles", render: "editing video",
  video_qa: "checking the video", metadata: "writing titles", assets: "finding footage", animate: "animating",
  playback_check: "test-playing", schedule: "scheduling", publish: "uploading", verify: "verifying", analytics: "reading analytics", portfolio: "reviewing channels",
};

export function mood(w) {
  if (w.state === "off") return { mood: "sleepy", face: "😴", say: "switched off, sleeping" };
  if (w.state === "down") return { mood: "broken", face: "🔧", say: "not checking in" };
  if (w.state === "working") {
    const job = JOB[w.job_kind] || w.job_kind;
    if ((w.queued || 0) > 25 || (w.job_seconds || 0) > 600) return { mood: "dizzy", face: "😵", say: `${job}, overworked` };
    if ((w.queued || 0) > 10) return { mood: "stressed", face: "😅", say: `${job}, ${w.queued} jobs waiting` };
    if ((w.job_seconds || 0) > 240) return { mood: "intense", face: "😤", say: `${job}, long job` };
    if (w.job_seconds != null && w.job_seconds < 20) return { mood: "excited", face: "🤩", say: `starting: ${job}` };
    return { mood: "focused", face: "😐", say: job };
  }
  if (shouldReturnToQuarters(w)) return { mood: "sleepy", face: "😴", say: "sleeping in the quarters" };
  if (w.last_status === "done" && w.last_ago_s != null && w.last_ago_s < 60) {
    if (w.done_today >= 50) return { mood: "love", face: "😍", say: "loving this day" };
    if (w.done_today >= 20) return { mood: "proud", face: "🌟", say: "on a roll" };
    return { mood: "happy", face: "😄", say: "just finished a job" };
  }
  if ((w.last_status === "dead" || w.last_status === "failed") && w.last_ago_s != null && w.last_ago_s < 900) return { mood: "upset", face: "😠", say: "a job failed" };
  const minutes = Number.isFinite(w.last_ago_s) ? Math.max(1, Math.ceil((900 - w.last_ago_s) / 60)) : null;
  const say = minutes == null ? "idle in workroom" : `idle · quarters in ${minutes}m`;
  if (w.last_ago_s > 480) return { mood: "bored", face: "🥱", say };
  return { mood: "idle", face: "…", say };
}

// What a resting bot dreams about: the work it already did, so it can rest without guilt.
export function dreamOf(w) {
  if (w.done_today > 0) return `✅ ${w.done_today} today`;
  if (w.done_total > 0) return `⭐ ${w.done_total} done`;
  return null;
}

// The four views cut from the reference art. Screen visible facing se/sw, back plate facing ne/nw.
const SPRITES = { sw: [sw, swAccent], se: [se, seAccent], ne: [ne, neAccent], nw: [nw, nwAccent] };
const BOT_W = 44, BOT_H = BOT_W * sw.height / sw.width;

function Bot({ b, onHover }) {
  const [x, y] = center(b.pos[0], b.pos[1], b.z);
  const [fx, fy] = center(b.from[0], b.from[1], b.fromZ);
  // what is happening to the bot right now shows over its general mood
  const calm = !["sleepy", "broken", "dizzy", "upset"].includes(b.mood);
  const expression = calm && b.blocked ? "annoyed" : calm && b.greeting ? "wink" : b.mood === "idle" && b.moving ? "looking" : b.mood;
  return (
    <g className={`bot2 m-${b.mood}`} transform={`translate(${x},${y})`} role="img"
       aria-label={`${b.role}: ${b.say}${b.dream ? ` (${b.dream})` : ""}${b.job_target ? ` (${b.job_target})` : ""}`}
       onMouseEnter={() => onHover(b.name)} onMouseLeave={() => onHover(null)}>
      {/* keyed by step so the hop replays: starts at the previous block and arcs onto this one */}
      <g key={b.pos.join()} className={b.moving ? "hopping" : undefined} style={{ "--dx": `${fx - x}px`, "--dy": `${fy - y}px` }}>
        <ellipse cx="0" cy="0" rx="18" ry="8" fill="#000" opacity=".18" />
        <g className="sprite">
          {/* the orange parts are a separate layer, hue-shifted to this worker's colour */}
          {SPRITES[b.facing].map((img, i) => <image key={i} href={img.src} x={-BOT_W / 2} y={8 - BOT_H} width={BOT_W} height={BOT_H}
            style={i ? { filter: `hue-rotate(${b.hue - ART_HUE}deg)` } : undefined} />)}
          <Face kind={expression} facing={b.facing} />
        </g>
        {b.mood === "dizzy" && <DizzyStars />}
        {b.mood === "sleepy" && !b.moving && <text className="zzz2" x="12" y="-40" fill="#8b5cf6" fontSize="11" fontWeight="800">zZ</text>}
        {/* facing away the screen is hidden, so the mood floats above instead */}
        {(b.facing === "ne" || b.facing === "nw") && !["idle", "sleepy"].includes(b.mood) && <text x="17" y="-42" fontSize="12">{b.face}</text>}
      </g>
    </g>
  );
}

// Cave clutter: a cluster of crystals or a couple of boulders.
function Rubble({ kind, x, y, z, color }) {
  const [cx, cy] = at(x, y, z);
  return (
    <g transform={`translate(${cx},${cy})`}>
      {kind === "crystal" ? (
        <g fill={color} fillOpacity=".75">
          <polygon points="-12,0 -14,-14 -9,-20 -6,-12 -6,2" /><polygon points="-6,3 -5,-24 1,-32 5,-22 4,4" /><polygon points="5,2 9,-13 14,-17 14,-4 9,3" />
        </g>
      ) : (
        <g fill="#c9c3bd"><polygon points="-14,0 -9,-11 1,-12 5,-3 -3,4" /><polygon points="2,3 6,-6 13,-5 15,2 8,6" /></g>
      )}
    </g>
  );
}

// A block of the landscape below the town.
function ground(town, x, y) {
  const { water, asset } = town.scenery.get(key(x, y)), n = hash(x, y), h = water ? -LV - 4 : -LV;
  const shaded = (a, b) => town.cells.has(key(a, b)); // a floor behind casts onto this tile
  const strip = (pts) => <polygon className="tx-shadow" points={poly(pts.map(([u, v]) => at(x + u, y + v, h)))} />;
  return (
    <g>
      <Block x={x} y={y} w={1} d={1} h={h - BASE} z={BASE} cls={water ? "water" : n % 4 ? "grass" : "meadow"} />
      <Texture kind={water ? "water" : "grass"} x={x} y={y} h={h} n={n} />
      {water && <Shore x={x} y={y} h={h} n={n} dry={[[-1, 0], [1, 0], [0, -1], [0, 1]].map(([a, b]) => !town.scenery.get(key(x + a, y + b))?.water)} />}
      {shaded(x - 1, y) && strip([[0, 0], [0.35, 0], [0.35, 1], [0, 1]])}
      {shaded(x, y - 1) && strip([[0, 0], [1, 0], [1, 0.35], [0, 0.35]])}
      {asset && <Asset kind={asset} x={x} y={y} h={h} />}
    </g>
  );
}

// One floor block, with whatever stands on it: back walls, a door, a prop, a desk or a bed.
function tile(town, x, y, owners) {
  const cell = town.cells.get(key(x, y)), h = cell.z * LV;
  const room = cell.room === "quarters" ? town.quarters : town.rooms[cell.room];
  const owner = owners[cell.room];
  const hue = owner?.hue ?? (cell.room === "quarters" ? 255 : 35);
  const surface = cell.room === null ? "plank" : room.cave ? "grass" : owner?.floor || "stone";
  // a rug in the owner's colour round the work spot
  const rug = owner && Math.abs(x - room.spot[0]) <= 1 && Math.abs(y - room.spot[1]) <= 1 && !cell.blocked;
  const n = hash(x, y);
  const quad = (a, b, from, to) => poly([at(...a, h + from), at(...b, h + from), at(...b, h + to), at(...a, h + to)]);
  // Back walls on built rooms only, open wherever a trail arrives; every few blocks gets an arched door.
  const wall = (a, b, nx, ny, light) => {
    if (!room || room.cave || town.cells.has(key(nx, ny))) return null;
    const arch = Math.abs(x * 3 + y * 5) % 7 === 0;
    const point = (t, up) => at(a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t, h + up);
    return (
      <>
        <polygon points={quad(a, b, 0, WALL)} className={light} />
        <polygon points={quad(a, b, WALL * 0.5, WALL * 0.5 + 0.8)} className="tx-mortar" />
        <polygon points={quad(a, b, WALL, WALL + 3)} className="cap" />
        {owner && !arch && Math.abs(x * 5 + y * 3) % 4 === 0 && (
          <><polygon points={poly([point(0.2, 5), point(0.8, 5), point(0.8, 18), point(0.2, 18)])} className="poster" />
            <text x={point(0.5, 8)[0]} y={point(0.5, 8)[1]} textAnchor="middle" fontSize="9">{owner.icon}</text></>
        )}
        {arch && <polygon points={poly([point(0.22, 0), point(0.22, 12), point(0.36, 16), point(0.5, 17), point(0.64, 16), point(0.78, 12), point(0.78, 0)])} className="door" />}
      </>
    );
  };
  let item = null;
  if (cell.prop === "desk") {
    const [sx, sy] = at(x + 0.5, y + 0.5, h + 16);
    item = <><Block x={x + 0.1} y={y + 0.2} w={0.8} d={0.55} h={15} z={h} {...WOOD} />
      <rect className={owner.busy ? "screen on" : "screen"} x={sx - 9} y={sy - 15} width="18" height="13" fill={owner.busy ? owner.color : "#3b4252"} /></>;
  } else if (cell.prop === "crystal" || cell.prop === "rock") {
    item = <Rubble kind={cell.prop} x={x + 0.5} y={y + 0.5} z={h} color={owner.color} />;
  } else if (cell.prop) {
    item = <Prop kind={owner.props[Number(cell.prop.slice(1))]} x={x} y={y} z={h} color={owner.color} busy={owner.busy} />;
  } else if (cell.bed != null) {
    item = <><Block x={x + 0.08} y={y + 0.08} w={0.84} d={0.84} h={3} z={h} top={owners[cell.bed].color} left="#8b5e3c" right="#6e482c" />
      <Block x={x + 0.14} y={y + 0.14} w={0.3} d={0.55} h={3} z={h + 3} top="#fffaf0" left="#e5d9c3" right="#d6c7ad" /></>;
  }
  return (
    <g style={{ "--h": hue }}>
      <Block x={x} y={y} w={1} d={1} h={h - BASE} z={BASE} cls={surface === "grass" ? "grass" : cell.room === null ? "walk" : "floor"} />
      <polygon className="tx-strata" points={poly([at(x, y + 1, h - 8), at(x + 1, y + 1, h - 8), at(x + 1, y, h - 8), at(x + 1, y, h - 11), at(x + 1, y + 1, h - 11), at(x, y + 1, h - 11)])} />
      <Texture kind={surface} x={x} y={y} h={h} n={n} />
      {rug && <polygon className="rug" points={poly([at(x, y, h), at(x + 1, y, h), at(x + 1, y + 1, h), at(x, y + 1, h)])} />}
      {wall([x, y], [x, y + 1], x - 1, y, "wall-l")}
      {wall([x, y], [x + 1, y], x, y - 1, "wall-r")}
      {item}
    </g>
  );
}

// Placeholder platforms in roughly the town's footprint, shown until the first worker list arrives.
const SKELETON = [[0, 0, 5], [-8, 3, 3], [3, -8, 3], [8, -2, 3], [-2, 8, 3], [-11, 11, 3], [11, -11, 3]];
function TownSkeleton() {
  return (
    <svg className="skeleton" viewBox="-600 -240 1200 480" role="status" aria-label="Loading the worker town">
      {[...SKELETON].sort((a, b) => a[0] + a[1] - b[0] - b[1]).map(([x, y, size], i) => (
        <g key={i} style={{ animationDelay: `${i * 0.12}s` }}>
          <Block x={x - size / 2} y={y - size / 2} w={size} d={size} h={16} cls="bone" />
        </g>
      ))}
    </svg>
  );
}

function RoomSign({ room, label, task, color }) {
  const [x, y] = at(room.x + 0.2, room.y + 0.2, room.z * LV + WALL + 16);
  const width = Math.max(72, Math.max(label.length, task?.length || 0) * 6.8 + 22);
  return (
    <g className="room-sign" transform={`translate(${x},${y})`}>
      <rect x={-width / 2} y={task ? -15 : -10} width={width} height={task ? 30 : 20} rx="3" fill="#2b2430" stroke={color} strokeWidth="2" />
      <text x="0" y={task ? -3 : 4} textAnchor="middle" fill="#fff" fontSize="11.5" fontWeight="700">{label}</text>
      {task && <text x="0" y="10" textAnchor="middle" fill="#ddd" fontSize="10">{task}</text>}
    </g>
  );
}

const facingFor = ([ax, ay], [bx, by]) => (bx > ax ? "se" : by > ay ? "sw" : bx < ax ? "nw" : "ne");

// One tick of the town: decide where each bot is headed, then let them all take a hop without colliding.
function advance(town, bots, workers, still) {
  const taken = new Set(Object.values(bots).map((b) => key(...b.pos)));
  const plan = workers.map((w, i) => {
    const asleep = shouldReturnToQuarters(w), home = asleep ? town.beds[i] : town.rooms[i].spot;
    const bot = bots[w.name];
    if (!bot || still || !town.cells.has(key(...bot.pos))) return { pos: home, target: home, facing: "sw" };
    let target = home;
    if (w.state === "down") target = null;
    else if (w.state !== "working" && !asleep && town.cells.get(key(...bot.pos)).room === i) {
      // idle in its own room: finish the stroll it is on, now and then start another
      target = bot.target && town.cells.get(key(...bot.target))?.room === i ? bot.target : bot.pos;
      if (key(...target) === key(...bot.pos) && Math.random() < 0.15) {
        const near = neighbors(town.cells, bot.pos).filter((c) => town.cells.get(key(...c)).room === i && !taken.has(key(...c)));
        target = near[Math.floor(Math.random() * near.length)] || bot.pos;
      }
    }
    return { ...bot, target, atWork: w.state === "working" || asleep };
  });
  return Object.fromEntries(stepBots(town.cells, plan).map((b, i) => {
    const moved = key(...b.from) !== key(...b.pos);
    const facing = moved ? facingFor(b.from, b.pos) : b.atWork && !b.blocked ? "sw" : b.facing;
    return [workers[i].name, { ...b, facing }];
  }));
}

export default function Office() {
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);
  const [viewMode, setViewMode] = useState("town");
  const [gl, setGl] = useState(false);
  useEffect(() => setGl(canGL()), []);
  const [positions, setPositions] = useState({});
  const [hover, setHover] = useState(null);
  const wx = useWeather();
  const workersRef = useRef([]);
  const roster = data?.workers || [];
  const town = useMemo(() => buildTown(roster.length), [roster.length]);
  useEffect(() => {
    let alive = true;
    const load = () => fetch("/api/workers").then((r) => r.json())
      .then((d) => {
        if (!alive) return;
        if (d.error) { setError(d.error); return; }
        workersRef.current = d.workers || [];
        useWorld.getState().setData(d);
        setData(d);
        setError(null);
      })
      .catch((e) => alive && setError(e.message));
    load();
    const t = setInterval(load, 4000);
    return () => { alive = false; clearInterval(t); };
  }, []);
  useEffect(() => {
    const still = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    const step = () => setPositions((bots) => advance(town, bots, workersRef.current, still));
    step();
    const t = setInterval(step, STEP_MS);
    return () => clearInterval(t);
  }, [town]);

  const seen = new Map(), totals = new Map();
  for (const w of roster) totals.set(w.kind, (totals.get(w.kind) || 0) + 1);
  const bots = roster.map((w, i) => {
    const ordinal = (seen.get(w.kind) || 0) + 1;
    seen.set(w.kind, ordinal);
    const label = roomLabel(w.kind || ""), m = mood(w);
    const here = positions[w.name];
    const pos = here && town.cells.has(key(...here.pos)) ? here.pos : town.rooms[i].spot;
    const from = here && town.cells.has(key(...here.from)) ? here.from : pos;
    const moving = key(...pos) !== key(...from);
    return { ...w, ...m, ...theme(i), role: totals.get(w.kind) > 1 ? `${label} #${ordinal}` : label, ...roomTheme(w.kind || ""),
      busy: BUSY.includes(m.mood), pos, from, moving, blocked: Boolean(here?.blocked), facing: here?.facing || "sw",
      z: town.cells.get(key(...pos)).z, fromZ: town.cells.get(key(...from)).z,
      dream: shouldReturnToQuarters(w) ? dreamOf(w) : null };
  });
  for (const b of bots) b.greeting = b.moving && bots.some((o) => o !== b && o.moving && Math.abs(o.pos[0] - b.pos[0]) + Math.abs(o.pos[1] - b.pos[1]) <= 1);

  // Floor tiles only change when a room's owner or busy state does, not on every hop.
  const looks = bots.map((b) => `${b.kind}:${b.busy}`).join("|");
  const tiles = useMemo(() => {
    if (!bots.length) return [];
    return [[town.cells, tile], [town.scenery, ground]].flatMap(([map, draw]) => [...map.keys()].map((k) => {
      const [x, y] = k.split(",").map(Number);
      return { d: x + y, el: <g key={k}>{draw(town, x, y, bots)}</g> };
    }));
  }, [town, looks]); // eslint-disable-line react-hooks/exhaustive-deps
  // Painter's order. A hopping bot sorts with the nearer of its two blocks so neither one covers it.
  const scene = [...tiles, ...bots.map((b) => ({
    d: Math.max(b.pos[0] + b.pos[1], b.from[0] + b.from[1]) + 0.5, el: <Bot key={b.name} b={b} onHover={setHover} />,
  }))].sort((a, b) => a.d - b.d);

  const q = town.quarters;
  const corners = [...town.cells, ...town.scenery].map(([k, c]) => { const [x, y] = k.split(",").map(Number); return center(x, y, c.z ?? -1); });
  const xs = corners.map((c) => c[0]), ys = corners.map((c) => c[1]);
  const minX = Math.min(...xs) - 30, maxX = Math.max(...xs) + 30;
  const minY = Math.min(...ys) - 70, maxY = Math.max(...ys) + SLAB + 20;

  const hb = bots.find((b) => b.name === hover);
  const tip = hb && (() => {
    const [a, b] = center(hb.pos[0], hb.pos[1], hb.z);
    const l2 = [hb.say, hb.job_target?.replace(/^P-\d{4}-\d{2}-/, "P-"), hb.dream].filter(Boolean).join(" · ");
    const w = l2.length * 5.7 + 20;
    return (
      <g pointerEvents="none" transform={`translate(${a},${b - 58})`}>
        <rect x={-w / 2} y="-18" width={w} height="26" rx="8" className="tip-box" />
        <text x="0" y="0" textAnchor="middle" className="tip1">{l2}</text>
      </g>
    );
  })();

  return (
    <section className="house-screen" onDoubleClick={() => setViewMode((m) => (m === "town" ? "workflow" : "town"))}>
      {error && <p className="error">Can't reach the workers right now: {error}</p>}
      {viewMode === "workflow" ? (
        <WorkflowCanvas workers={roster} jobs={data?.jobs || {}} queuedByKind={data?.queued_by_kind || {}} />
      ) : gl ? (
        <div className="floor2 town"><World3D onFail={() => setGl(false)} /></div>
      ) : (
        <div className="floor2 town" data-wx={wx}>
          {roster.length ? (
            <svg viewBox={`${minX} ${minY} ${maxX - minX} ${maxY - minY}`} role="group" aria-label={`Isometric worker town: ${town.rooms.length} worker rooms, ${bots.filter((b) => b.busy).length} workers active, ${data?.jobs?.queued || 0} jobs queued, ${data?.jobs?.dead || 0} need attention.`}>
              {scene.map((item) => item.el)}
              <Weather wx={wx} box={[minX, minY, maxX - minX, maxY - minY]} />
              {bots.map((b, i) => <RoomSign key={b.name} room={town.rooms[i]} label={`${b.icon} ${b.role}`} color={b.color} task={b.state === "working" ? JOB[b.job_kind] || b.job_kind : null} />)}
              <RoomSign room={q} label="Sleeping quarters" color="#8b7bd8" />
              {tip}
            </svg>
          ) : data ? <p className="note">No workers have checked in yet.</p> : !error && <TownSkeleton />}
        </div>
      )}
    </section>
  );
}
