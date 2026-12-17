"use client";
import { Component, useEffect, useMemo, useRef, useState } from "react";
import * as THREE from "three";
import { Canvas, useFrame, useThree } from "@react-three/fiber";
import { OrbitControls, PerformanceMonitor } from "@react-three/drei";
import Link from "next/link";
import Ground from "./Ground";
import { Fireflies } from "./Island";
import { disposeShared } from "./props";
import { buildTown } from "../../lib/town.mjs";
import { sky } from "./sky";
import { makeFrame, topY, wx, wz } from "./groundData.mjs";
import { roomTheme } from "../office/rooms";
import Worker from "./Worker";
import { disposeFaces } from "./faces";
import { api, useWorld } from "./store";
import { botPersona, botRoomSpot, hrefFor, persona, purposeFor, roleName, roomLabel, summarize, taskBots, taskLabel, workerLook } from "./state.mjs";

const hueOf = (i) => Math.round(32 + i * 137.5) % 360;
const botHue = (b) => (hueOf(b.i) + b.j * 37) % 360;

const IDLE_MS = 25000;
const pickedBot = (sel = useWorld.getState().selected) => (sel?.type === "worker" ? api.bots[sel.id] : null);

function Rig({ ext, focus, home }) {
  const { camera, size, controls } = useThree();
  const HOME_TARGET = useMemo(() => new THREE.Vector3(...home), [home]);
  const base = useRef({ zoom: 12 }), goal = useRef(null), zoomed = useRef(false), last = useRef(performance.now());
  const fit = () => {
    const k = Math.max(34, ext * 0.95);
    camera.position.set(HOME_TARGET.x + k, HOME_TARGET.y + k * 0.82, HOME_TARGET.z + k);
    camera.zoom = base.current.zoom = Math.max(4, size.width / (ext * 1.3));
    camera.updateProjectionMatrix();
    base.current.pos = camera.position.clone();
    controls?.target.copy(HOME_TARGET); controls?.update(); controls?.saveState();
  };
  useEffect(fit, [size.width, size.height, controls, ext, HOME_TARGET]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    api.controls = controls;
    api.reset = () => { last.current = performance.now(); goal.current = null; zoomed.current = false; useWorld.getState().select(null); controls?.reset(); };
    api.zoomBy = (k) => { last.current = performance.now(); goal.current = null; camera.zoom = Math.max(3, Math.min(90, camera.zoom * k)); camera.updateProjectionMatrix(); };
    const stop = () => { goal.current = null; last.current = performance.now(); };
    controls?.addEventListener("start", stop);
    return () => { api.controls = null; controls?.removeEventListener("start", stop); };
  }, [controls, camera]);
  useEffect(() => useWorld.subscribe((s, prev) => {
    if (s.selected === prev.selected || !controls) return;
    last.current = performance.now();
    const sel = s.selected, at = sel && focus[sel.type === "worker" ? `w:${sel.id}` : sel.id];
    const bot = pickedBot(sel);
    const begin = (g) => { goal.current = { ...g, from: controls.target.clone(), cam: camera.position.clone(), z0: camera.zoom, e: 0 }; };
    if (bot) begin({ bot: true, t: bot.clone(), z: Math.min(90, Math.max(base.current.zoom * 2.5, Math.min(size.width, size.height) / 8)) });
    else if (at) begin({ t: new THREE.Vector3(at[0], at[1], at[2]), z: Math.min(90, Math.max(base.current.zoom * 1.6, Math.min(size.width / (at[3] * 0.82 + 3), size.height / (at[3] * 0.5 + 7)))) });
    else if (!sel && zoomed.current) begin({ t: HOME_TARGET.clone(), z: base.current.zoom });
    zoomed.current = Boolean(bot || at);
    if (goal.current && s.reduced) {
      const d = goal.current.t.clone().sub(controls.target);
      controls.target.add(d); camera.position.add(d); camera.zoom = goal.current.z; camera.updateProjectionMatrix(); controls.update(); goal.current = null;
    }
  }), [controls, camera, focus, size.width, size.height, HOME_TARGET]);
  useFrame((_, dt) => {
    const bot = pickedBot();
    if (bot) last.current = performance.now();
    if (!goal.current && controls && base.current.pos && performance.now() - last.current > IDLE_MS) {
      const away = camera.position.distanceTo(base.current.pos) > 0.5 || Math.abs(camera.zoom - base.current.zoom) > 0.05 || controls.target.distanceTo(HOME_TARGET) > 0.2;
      last.current = performance.now();
      if (away) {
        zoomed.current = false;
        if (useWorld.getState().selected) useWorld.getState().select(null);
        goal.current = { t: HOME_TARGET.clone(), z: base.current.zoom, pos: base.current.pos.clone(), from: controls.target.clone(), cam: camera.position.clone(), z0: camera.zoom, e: 0 };
      }
    }
    const g = goal.current;
    if (!controls) return;
    if (!g) {
      if (bot) { camera.position.add(bot).sub(controls.target); controls.target.copy(bot); controls.update(); }
      return;
    }
    if (g.bot && bot) g.t.copy(bot);
    g.e = Math.min(1, g.e + dt / 0.55);
    const k = g.e * g.e * g.e * (g.e * (g.e * 6 - 15) + 10), at = g.from.clone().lerp(g.t, k);
    if (g.pos) camera.position.lerpVectors(g.cam, g.pos, k); else camera.position.copy(g.cam).add(at.clone().sub(g.from));
    controls.target.copy(at);
    camera.zoom = g.z0 + (g.z - g.z0) * k; camera.updateProjectionMatrix(); controls.update();
    if (g.e >= 1) goal.current = null;
  });
  return null;
}

const mix = (a, b, k) => a + (b - a) * k, DAY = new THREE.Color("#fff1d6"), NIGHT = new THREE.Color("#7f9bff"), tint = new THREE.Color();
function useDayNight(L) {
  useEffect(() => {
    const root = document.documentElement, mq = matchMedia("(prefers-color-scheme: dark)");
    const read = () => { sky.target = (root.dataset.theme || (mq.matches ? "dark" : "light")) === "dark" ? 1 : 0; };
    read(); sky.night = sky.target;
    const mo = new MutationObserver(read);
    mo.observe(root, { attributes: true, attributeFilter: ["data-theme"] });
    mq.addEventListener("change", read);
    return () => { mo.disconnect(); mq.removeEventListener("change", read); };
  }, []);
  let tick = 0;
  useFrame((_, dt) => {
    const sh = L.sun.current?.shadow;
    if (sh) { sh.autoUpdate = false; if (tick++ % 6 === 0) sh.needsUpdate = true; }
    const reduced = useWorld.getState().reduced, d = sky.target - sky.night;
    if (Math.abs(d) > 0.001) sky.night = reduced ? sky.target : sky.night + d * Math.min(1, dt * 1.6); else if (d) sky.night = sky.target;
    const n = sky.night;
    if (L.amb.current) L.amb.current.intensity = mix(0.55, 0.5, n);
    if (L.hemi.current) L.hemi.current.intensity = mix(0.45, 0.42, n);
    if (L.sun.current) { L.sun.current.intensity = mix(2.9, 0.85, n); L.sun.current.color.copy(tint.copy(DAY).lerp(NIGHT, n)); }
    if (L.rim.current) L.rim.current.intensity = mix(0.9, 0.8, n);
    const s = document.documentElement.style, v = n.toFixed(3);
    if (s.getPropertyValue("--night") !== v) s.setProperty("--night", v);
  });
}

const POOL = 5;
function RoomLights({ town, frame, small }) {
  const { controls } = useThree(), refs = useRef([]), slots = useRef(Array.from({ length: POOL }, () => ({ room: -1, fade: 0 }))), [on, setOn] = useState(sky.night > 0.02);
  const spots = useMemo(() => [town.quarters, ...town.rooms].map((r) => ({ p: [wx(frame, r.x + r.w / 2), topY(r.z) + 2.4, wz(frame, r.y + r.d / 2)], d: Math.max(r.w, r.d) * 1.1 })), [town, frame]);
  useFrame((_, dt) => {
    const now = sky.night > 0.02; if (now !== on) setOn(now);
    const at = controls?.target, want = spots.map((s, i) => [i, at ? Math.hypot(s.p[0] - at.x, s.p[2] - at.z) : i]).sort((a, b) => a[1] - b[1]).slice(0, POOL).map((e) => e[0]);
    slots.current.forEach((sl, k) => {
      const l = refs.current[k]; if (!l) return;
      if (sl.room >= 0 && want.includes(sl.room)) sl.fade = Math.min(1, sl.fade + dt * 3);
      else { sl.fade = Math.max(0, sl.fade - dt * 4); if (sl.fade === 0) { const free = want.find((r) => !slots.current.some((o) => o.room === r)); sl.room = free ?? -1; if (free !== undefined) { const s = spots[free]; l.position.set(...s.p); l.distance = s.d; } } }
      const s = spots[sl.room]; l.intensity = s ? sky.night * s.d * 0.32 * sl.fade : 0;
    });
  });
  if (small || !on) return null;
  return Array.from({ length: POOL }, (_, k) => <pointLight key={k} ref={(l) => (refs.current[k] = l)} color="#ffc977" intensity={0} decay={0.5} />);
}

function Scene({ small, town, frame, bots }) {
  const workers = useWorld((s) => s.workers);
  const looks = useMemo(() => bots.map((b) => workerLook(b.w)), [bots]);
  const owners = useMemo(() => workers.map((w, i) => ({ kind: w.kind || "", hue: hueOf(i), color: `hsl(${hueOf(i)}, 92%, 54%)`, ...roomTheme(w.kind || "") })), [workers.map((w) => w.kind).join("|")]); // eslint-disable-line react-hooks/exhaustive-deps
  const bedColors = useMemo(() => bots.map((b) => `hsl(${botHue(b)}, 92%, 54%)`), [bots]);
  const busyRooms = useMemo(() => new Set(workers.flatMap((w, i) => (w.state === "working" ? [i] : []))), [workers]);
  const roomCells = useMemo(() => town.rooms.map((r) => [...town.cells].filter(([, c]) => c.room === r.id && !c.blocked).map(([k]) => k.split(",").map(Number))), [town]);
  useEffect(() => () => { disposeFaces(); disposeShared(); }, []);
  const e = frame.ext, L = { amb: useRef(), hemi: useRef(), sun: useRef(), rim: useRef() };
  useDayNight(L);
  const flySpots = useMemo(() => [...town.scenery].filter(([, s]) => !s.water).map(([k]) => { const [x, y] = k.split(",").map(Number); return [wx(frame, x), wz(frame, y), topY(-1)]; }), [town, frame]);
  return (
    <>
      <ambientLight ref={L.amb} intensity={0.55} color="#cfe3ff" />
      <hemisphereLight ref={L.hemi} args={["#bcd8ff", "#6b4a3a", 0.45]} />
      <directionalLight ref={L.sun} position={[e * 0.9, e * 1.1, e * 0.25]} color="#fff1d6" intensity={2.9} castShadow={!small} shadow-mapSize={[2048, 2048]} shadow-bias={-0.0004} shadow-normalBias={0.04} shadow-camera-left={-e * 1.1} shadow-camera-right={e * 1.1} shadow-camera-top={e * 1.1} shadow-camera-bottom={-e * 1.1} shadow-camera-far={e * 5} />
      <directionalLight ref={L.rim} position={[-e * 0.8, e * 0.6, -e * 0.7]} color="#9ec8ff" intensity={0.9} />
      <Fireflies spots={flySpots} />
      <RoomLights town={town} frame={frame} small={small} />
      <Ground town={town} frame={frame} owners={owners} busyRooms={busyRooms} bedColors={bedColors} />
      {bots.map((b, n) => {
        const room = town.rooms[b.i];
        if (!room) return null;
        const workSpot = botRoomSpot(room, roomCells[b.i], b.j);
        const bed = town.beds[b.botIndex] || town.beds[b.i] || workSpot;
        const home = looks[n].asleep ? bed : workSpot;
        return <Worker key={b.id} id={b.id} w={b.w} look={looks[n]} home={home} hue={botHue(b)} town={town} frame={frame} roomCells={roomCells[b.i]} still={b.w.state === "down"} />;
      })}
    </>
  );
}

class Boundary extends Component {
  state = { failed: false };
  static getDerivedStateFromError() { return { failed: true }; }
  componentDidCatch() { this.props.onFail?.(); }
  render() { return this.state.failed ? null : this.props.children; }
}

const ago = (s) => (s == null ? "unknown" : s < 90 ? `${Math.round(s)}s ago` : s < 5400 ? `${Math.round(s / 60)}m ago` : `${Math.round(s / 3600)}h ago`);
const isProdId = (v) => typeof v === "string" && /^P-\d{4}-\d{2}-\d+$/.test(v);

function botDotClass(w, look) {
  if (w.state === "working") return "dot-working";
  if (w.state === "waiting") return "dot-waiting";
  if (w.state === "down" || look.anim === "error") return "dot-down";
  if (look.asleep) return "dot-asleep";
  return "dot-idle";
}

function Info({ item, workers, bots, onSelect }) {
  if (!item) return null;
  if (item.type === "building") {
    if (item.id === "quarters") {
      const asleep = bots.filter((b) => workerLook(b.w).asleep);
      return {
        title: "Sleeping quarters",
        badge: `${asleep.length} / ${bots.length} resting`,
        body: (
          <>
            <p>Each worker and task bot has its own bed here when switched off or idle for 15+ minutes.</p>
            <dl>
              <dt>Resting now</dt>
              <dd>{asleep.length ? asleep.slice(0, 10).map((b) => `${botPersona(b.id, bots)} (${b.taskTitle})`).join(", ") + (asleep.length > 10 ? ` +${asleep.length - 10} more` : "") : "nobody"}</dd>
            </dl>
          </>
        ),
        href: "/workers",
      };
    }
    const idx = Number(item.id.slice(1));
    const w = workers[idx];
    if (!w) return null;
    const roomBots = bots.filter((b) => b.i === idx);
    return {
      title: roomLabel(w.kind),
      badge: w.host && w.host !== "emeruth" ? `${w.host} · ${w.state || "idle"}` : (w.state || "idle"),
      body: (
        <>
          <p>{purposeFor(w.kind)}</p>
          <dl>
            <dt>Runner</dt><dd>{w.name} ({w.host || "emeruth"})</dd>
            <dt>Queued</dt><dd>{w.queued ?? 0}</dd>
            <dt>Done</dt><dd>{w.done_today ?? 0} today · {w.done_total ?? 0} total</dd>
          </dl>
          {roomBots.length > 0 && onSelect && (
            <div className="world-subbots">
              <span>Bots in this room ({roomBots.length})</span>
              <ul>
                {roomBots.map((b) => {
                  const lk = workerLook(b.w);
                  return (
                    <li key={b.id}>
                      <button type="button" onClick={() => onSelect({ type: "worker", id: b.id })}>
                        <i className={`w-dot ${botDotClass(b.w, lk)}`} />
                        <b>{botPersona(b.id, bots)}</b>
                        <em>{b.taskTitle}</em>
                      </button>
                    </li>
                  );
                })}
              </ul>
            </div>
          )}
        </>
      ),
      href: hrefFor(w.kind),
    };
  }
  const bot = bots.find((b) => b.id === item.id);
  if (!bot) return null;
  const { w } = bot, look = workerLook(w);
  return {
    title: botPersona(bot.id, bots),
    badge: bot.taskTitle,
    body: (
      <>
        <p>{roomLabel(w.kind)}{w.host && w.host !== "emeruth" ? ` · ${w.host}` : ""}</p>
        <dl>
          <dt>Task</dt><dd>{taskLabel(bot.task)} (<code>{bot.task}</code>)</dd>
          <dt>Status</dt><dd>{w.state || "unavailable"}: {look.say}</dd>
          {w.job_target && (
            <>
              <dt>Working on</dt>
              <dd>{isProdId(w.job_target) ? <Link href={`/review/${w.job_target}`}>{w.job_target}</Link> : w.job_target}</dd>
            </>
          )}
          <dt>Queued</dt><dd>{w.queued ?? 0}</dd>
          <dt>Last activity</dt><dd>{ago(w.last_ago_s)}</dd>
          <dt>Completed</dt><dd>{w.done_today ?? 0} today · {w.done_total ?? 0} total</dd>
        </dl>
      </>
    ),
    href: hrefFor(bot.task || w.kind),
  };
}

export default function World3D({ onFail, onToggleWorkflow }) {
  const workers = useWorld((s) => s.workers), loading = useWorld((s) => s.loading);
  const hover = useWorld((s) => s.hover), selected = useWorld((s) => s.selected);
  const jobs = useWorld((s) => s.jobs), queuedByKind = useWorld((s) => s.queuedByKind);
  const bots = useMemo(() => taskBots(workers, queuedByKind), [workers, queuedByKind]);
  const sum = useMemo(() => summarize(workers, jobs, queuedByKind), [workers, jobs, queuedByKind]);
  const small = useMemo(() => typeof innerWidth === "number" && innerWidth < 700, []);
  const tip = useRef(), wrap = useRef();
  const [rosterOpen, setRosterOpen] = useState(false);
  const [rosterTab, setRosterTab] = useState("bots");
  const [rosterFilter, setRosterFilter] = useState("");
  const { setReduced, setHover, select } = useWorld.getState();

  useEffect(() => {
    const mq = matchMedia("(prefers-reduced-motion: reduce)"), on = () => setReduced(mq.matches);
    on(); mq.addEventListener("change", on);
    return () => mq.removeEventListener("change", on);
  }, [setReduced]);

  const move = (e) => { if (tip.current) tip.current.style.transform = `translate(${e.clientX + 14}px,${e.clientY + 14}px)`; };
  const h = Info({ item: hover, workers, bots });
  const s = Info({ item: selected, workers, bots, onSelect: select });

  const town = useMemo(() => buildTown(workers.length, true, false, bots.length), [workers.length, bots.length]);
  const frame = useMemo(() => makeFrame(town), [town]);

  const focus = useMemo(() => {
    const at = (r) => [wx(frame, r.x + r.w / 2), topY(r.z) + 0.8, wz(frame, r.y + r.d / 2), r.w + r.d], out = { quarters: at(town.quarters) };
    workers.forEach((w, i) => { if (town.rooms[i]) out[`r${i}`] = at(town.rooms[i]); });
    bots.forEach((b) => { if (town.rooms[b.i]) out[`w:${b.id}`] = at(town.rooms[b.i]); });
    return out;
  }, [town, frame, workers, bots]);

  const [dpr, setDpr] = useState(small ? 1 : Math.min(1.5, typeof window === "undefined" ? 1 : window.devicePixelRatio || 1));
  const home = useMemo(() => [0, topY(town.quarters.z), 0], [town]);

  const q = rosterFilter.trim().toLowerCase();
  const visibleBots = bots.filter((b) => {
    if (rosterTab === "active" && b.w.state !== "working" && b.w.state !== "waiting") return false;
    if (!q) return true;
    return botPersona(b.id, bots).toLowerCase().includes(q)
      || b.taskTitle.toLowerCase().includes(q)
      || b.task.toLowerCase().includes(q)
      || roomLabel(b.w.kind).toLowerCase().includes(q);
  });

  const visibleRooms = [
    { id: "quarters", label: "Sleeping quarters", meta: `${bots.filter((b) => workerLook(b.w).asleep).length} resting`, dot: "dot-asleep" },
    ...workers.map((w, i) => {
      const lk = workerLook(w);
      const count = (w.kind || "").split("+").filter(Boolean).length || 1;
      return { id: `r${i}`, label: roomLabel(w.kind), meta: `${count} bot${count === 1 ? "" : "s"}${w.host && w.host !== "emeruth" ? ` · ${w.host}` : ""}`, dot: botDotClass(w, lk) };
    }),
  ].filter((r) => !q || r.label.toLowerCase().includes(q) || r.meta.toLowerCase().includes(q));

  return (
    <div className="world" ref={wrap} onPointerMove={move}>
      <Boundary onFail={onFail}>
        <Canvas orthographic shadows={!small} dpr={dpr} camera={{ position: [34, 28, 34], zoom: 12, near: -300, far: 600 }} gl={{ antialias: true }}
          onPointerMissed={() => select(null)} aria-label="Isometric voxel worker island">
          <PerformanceMonitor onDecline={() => setDpr(1)} onIncline={() => setDpr(Math.min(1.5, window.devicePixelRatio || 1))} />
          <Rig ext={frame.ext} focus={focus} home={home} />
          <OrbitControls makeDefault enableDamping minPolarAngle={0.5} maxPolarAngle={1.25} minZoom={6} maxZoom={90} />
          {workers.length > 0 && <Scene small={small} town={town} frame={frame} bots={bots} />}
        </Canvas>
      </Boundary>
      <div className="world-tools" role="toolbar" aria-label="Camera and town controls">
        <button type="button" onClick={() => api.zoomBy(1.25)} title="Zoom in" aria-label="Zoom in">+</button>
        <button type="button" onClick={() => api.zoomBy(0.8)} title="Zoom out" aria-label="Zoom out">−</button>
        <button type="button" onClick={() => api.reset()} title="Reset camera" aria-label="Reset camera">⌂</button>
        <button type="button" className={rosterOpen ? "on" : undefined} onClick={() => setRosterOpen((o) => !o)} title="Show all task bots and rooms" aria-label="Toggle crew roster" aria-expanded={rosterOpen}>☰</button>
        {onToggleWorkflow && <button type="button" onClick={onToggleWorkflow} title="Switch to pipeline flow diagram" aria-label="Switch to pipeline flow">⇄</button>}
        <button type="button" onClick={() => (document.fullscreenElement ? document.exitFullscreen() : wrap.current?.requestFullscreen?.())} title="Fullscreen" aria-label="Fullscreen">⛶</button>
      </div>
      {!loading && (
        <div className="world-hud-live" role="status" aria-label="Production summary">
          <button type="button" className="hud-pill" onClick={() => { setRosterOpen(true); setRosterTab("active"); }}>
            <i className="w-dot dot-working" />Working <b>{sum.working}</b>
          </button>
          <span className="hud-sep">·</span>
          <span>Idle <b>{sum.idle}</b></span>
          <span className="hud-sep">·</span>
          <span>Asleep <b>{sum.asleep}</b></span>
          <span className="hud-sep">·</span>
          <span>Queued <b>{sum.queued}</b></span>
          <span className="hud-sep">·</span>
          <button type="button" className="hud-pill" onClick={() => { setRosterOpen((o) => !o); setRosterTab("bots"); }}>
            <b>{sum.bots}</b> bots
          </button>
          {(sum.down > 0 || sum.dead > 0) && (
            <>
              <span className="hud-sep">·</span>
              <Link className="alert" href="/workers">
                {sum.down > 0 && `${sum.down} down`}{sum.down > 0 && sum.dead > 0 && ", "}{sum.dead > 0 && `${sum.dead} dead`}
              </Link>
            </>
          )}
        </div>
      )}
      {rosterOpen && (
        <aside className="world-drawer" aria-label="Task bots and rooms roster">
          <header className="world-drawer-head">
            <div className="world-drawer-tabs" role="tablist">
              <button type="button" role="tab" aria-selected={rosterTab === "bots"} className={rosterTab === "bots" ? "on" : undefined} onClick={() => setRosterTab("bots")}>Bots ({bots.length})</button>
              <button type="button" role="tab" aria-selected={rosterTab === "active"} className={rosterTab === "active" ? "on" : undefined} onClick={() => setRosterTab("active")}>Active ({bots.filter((b) => b.w.state === "working" || b.w.state === "waiting").length})</button>
              <button type="button" role="tab" aria-selected={rosterTab === "rooms"} className={rosterTab === "rooms" ? "on" : undefined} onClick={() => setRosterTab("rooms")}>Rooms ({workers.length})</button>
            </div>
            <button type="button" className="x" onClick={() => setRosterOpen(false)} aria-label="Close roster">×</button>
          </header>
          <input className="world-search" type="search" placeholder="Filter bot, task, or room…" value={rosterFilter} onChange={(e) => setRosterFilter(e.target.value)} />
          <ul className="world-drawer-list">
            {rosterTab === "rooms" ? (
              visibleRooms.map((r) => (
                <li key={r.id}>
                  <button type="button" onClick={() => select({ type: "building", id: r.id })} onMouseEnter={() => setHover({ type: "building", id: r.id })} onMouseLeave={() => setHover(null)}>
                    <i className={`w-dot ${r.dot}`} />
                    <span className="wd-main"><b>{r.label}</b><em>{r.meta}</em></span>
                  </button>
                </li>
              ))
            ) : visibleBots.length > 0 ? (
              visibleBots.map((b) => {
                const lk = workerLook(b.w);
                return (
                  <li key={b.id}>
                    <button type="button" className={selected?.type === "worker" && selected.id === b.id ? "on" : undefined}
                      onClick={() => select({ type: "worker", id: b.id })}
                      onMouseEnter={() => setHover({ type: "worker", id: b.id })}
                      onMouseLeave={() => setHover(null)}>
                      <i className={`w-dot ${botDotClass(b.w, lk)}`} />
                      <span className="wd-main">
                        <b>{botPersona(b.id, bots)} <small>{b.taskTitle}</small></b>
                        <em>{b.w.state === "working" ? (b.w.job_target || lk.say) : b.w.queued > 0 ? `${b.w.queued} queued` : lk.say}</em>
                      </span>
                    </button>
                  </li>
                );
              })
            ) : (
              <li className="wd-empty">No matching {rosterTab === "active" ? "active bots" : "bots"}.</li>
            )}
          </ul>
          <footer className="world-drawer-foot">
            <Link href="/workers">Manage workers &amp; dead jobs →</Link>
          </footer>
        </aside>
      )}
      {sum.recent.length > 0 && (
        <ol className="world-feed" aria-label="Recent activity">
          {sum.recent.map((r) => (
            <li key={r.id}>
              <b>{r.name}</b> {r.status === "done" ? "finished" : r.status} <i>{r.task || r.role}</i> {ago(r.ago)}
            </li>
          ))}
        </ol>
      )}
      {loading && <p className="world-note" role="status">Loading workers…</p>}
      {!loading && !workers.length && <p className="world-note">No workers have checked in yet.</p>}
      {h && !(selected && hover.type === selected.type && hover.id === selected.id) && (
        <div className="world-tip" ref={tip} role="tooltip">
          <b>{h.title}</b>{h.badge && <span className="world-badge">{h.badge}</span>}
          {h.body}
        </div>
      )}
      {s && (
        <aside className="world-panel" aria-live="polite">
          <button type="button" className="x" onClick={() => select(null)} aria-label="Close">×</button>
          <h2>{s.title}</h2>
          {s.badge && <p className="world-badge-row"><span className="world-badge">{s.badge}</span></p>}
          {s.body}
          <Link href={s.href}>Open in dashboard →</Link>
        </aside>
      )}
    </div>
  );
}
