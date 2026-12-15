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
import { persona, hrefFor, purposeFor, roleName, roomLabel, summarize, taskBots, workerLook } from "./state.mjs";

const hueOf = (i) => Math.round(32 + i * 137.5) % 360;

const IDLE_MS = 20000;
// Fits the island to the pane, and glides in to a room or bot when picked (and back out when dropped). A picked bot is followed.
const pickedBot = (sel = useWorld.getState().selected) => (sel?.type === "worker" ? api.bots[sel.id] : null);
function Rig({ ext, focus, home }) {
  const { camera, size, controls } = useThree();
  const HOME_TARGET = useMemo(() => new THREE.Vector3(...home), [home]); // the default view is centred on the town
  const base = useRef({ zoom: 12 }), goal = useRef(null), zoomed = useRef(false), last = useRef(performance.now());
  const fit = () => {
    const k = Math.max(34, ext * 0.95);
    camera.position.set(HOME_TARGET.x + k, HOME_TARGET.y + k * 0.82, HOME_TARGET.z + k);
    camera.zoom = base.current.zoom = Math.max(4, size.width / (ext * 1.3)); // fit to width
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
    else if (at) begin({ t: new THREE.Vector3(at[0], at[1], at[2]), z: Math.min(90, Math.max(base.current.zoom * 1.6, Math.min(size.width / (at[3] * 0.82 + 3), size.height / (at[3] * 0.5 + 7)))) }); // fit the whole room, walls and all
    else if (!sel && zoomed.current) begin({ t: new THREE.Vector3(0, 3, 0), z: base.current.zoom });
    zoomed.current = Boolean(bot || at);
    if (goal.current && s.reduced) { // no gliding: jump
      const d = goal.current.t.clone().sub(controls.target);
      controls.target.add(d); camera.position.add(d); camera.zoom = goal.current.z; camera.updateProjectionMatrix(); controls.update(); goal.current = null;
    }
  }), [controls, camera, focus, size.width, size.height]);
  useFrame((_, dt) => { // ease in and out over ~0.55 s (smootherstep), the camera keeps its angle and only slides and zooms
    const bot = pickedBot();
    if (bot) last.current = performance.now(); // following is not idling
    if (!goal.current && controls && base.current.pos && performance.now() - last.current > IDLE_MS) { // untouched for a while: ease back to the default view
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
    if (!g) { // glide done: keep the picked bot centred as it walks, at whatever angle and zoom the user chose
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
// Follows the page theme (light = day, dark = night): eases a 0..1 night value, dims the lights, and drives --night for the sky gradient and stars.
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

// Warm light pools inside every room (and the hall): invisible by day, they come on as night falls.
// Point lights are the costliest thing in the scene (every lit pixel pays for each one), so a fixed pool of 5 follows the camera: the rooms nearest the view centre
// get real light, the rest keep their glowing floor pools. A slot fades out before it moves to another room, so nothing pops.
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
  if (small || !on) return null; // by day no point lights exist at all: every lit surface is cheaper
  return Array.from({ length: POOL }, (_, k) => <pointLight key={k} ref={(l) => (refs.current[k] = l)} color="#ffc977" intensity={0} decay={0.5} />);
}

// The classic town's layout (lib/town.mjs): one room per worker round a sleeping hall, trails between, meadow and ponds around.
function Scene({ small, town, frame }) {
  const workers = useWorld((s) => s.workers);
  const bots = useMemo(() => taskBots(workers), [workers]);
  const looks = useMemo(() => bots.map((b) => workerLook(b.w)), [bots]);
  const owners = useMemo(() => workers.map((w, i) => ({ kind: w.kind || "", hue: hueOf(i), color: `hsl(${hueOf(i)}, 92%, 54%)`, ...roomTheme(w.kind || "") })), [workers.map((w) => w.kind).join("|")]); // eslint-disable-line react-hooks/exhaustive-deps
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
      {/* warm sun from the front-left (a cool moon at night): lit tops and faces, soft shadows */}
      <directionalLight ref={L.sun} position={[e * 0.9, e * 1.1, e * 0.25]} color="#fff1d6" intensity={2.9} castShadow={!small} shadow-mapSize={[2048, 2048]} shadow-bias={-0.0004} shadow-normalBias={0.04} shadow-camera-left={-e * 1.1} shadow-camera-right={e * 1.1} shadow-camera-top={e * 1.1} shadow-camera-bottom={-e * 1.1} shadow-camera-far={e * 5} />
      <directionalLight ref={L.rim} position={[-e * 0.8, e * 0.6, -e * 0.7]} color="#9ec8ff" intensity={0.9} />
      <Fireflies spots={flySpots} />
      <RoomLights town={town} frame={frame} small={small} />
      <Ground town={town} frame={frame} owners={owners} busyRooms={busyRooms} />
      {bots.map((b, n) => {
        const spot = town.rooms[b.i].spot, cs = roomCells[b.i].filter((c) => c[0] !== spot[0] || c[1] !== spot[1]);
        const home = b.j ? cs[(b.j * 5) % (cs.length || 1)] || spot : looks[n].asleep ? town.beds[b.i] : spot; // each extra task bot gets its own block in the room
        return <Worker key={b.id} id={b.id} w={b.w} look={looks[n]} home={home} hue={hueOf(b.i) + b.j * 37} town={town} frame={frame} roomCells={roomCells[b.i]} still={b.w.state === "down"} />;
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

function Info({ item, workers }) {
  if (!item) return null;
  if (item.type === "building") {
    if (item.id === "quarters") {
      const asleep = workers.filter((w) => workerLook(w).asleep);
      return { title: "Sleeping quarters", body: (<><p>Where idle and switched-off workers rest.</p><dl><dt>Resting</dt><dd>{asleep.length ? asleep.map((w) => persona(w.name, workers)).join(", ") : "nobody"}</dd></dl></>), href: "/workers" };
    }
    const w = workers[Number(item.id.slice(1))];
    if (!w) return null;
    return { title: roomLabel(w.kind), body: (<><p>{purposeFor(w.kind)}</p><dl><dt>Worker</dt><dd>{persona(w.name, workers)} · {w.name} ({w.state || "unavailable"})</dd><dt>Queued jobs</dt><dd>{w.queued ?? 0}</dd></dl></>), href: hrefFor(w.kind) };
  }
  const bot = taskBots(workers).find((b) => b.id === item.id);
  if (!bot) return null;
  const { w } = bot, look = workerLook(w);
  return {
    title: persona(w.name, workers) + (bot.task ? ` (${bot.task.replaceAll("_", " ")})` : ""),
    body: (<><p>{roleName(w.kind)}</p><dl><dt>Status</dt><dd>{w.state || "unavailable"}: {look.say}</dd>
      {w.job_target && <><dt>Task</dt><dd>{w.job_target}</dd></>}
      <dt>Last activity</dt><dd>{ago(w.last_ago_s)}</dd><dt>Done</dt><dd>{w.done_today ?? 0} today, {w.done_total ?? 0} total</dd></dl></>),
    href: hrefFor(w.kind),
  };
}

export default function World3D({ onFail }) {
  const workers = useWorld((s) => s.workers), loading = useWorld((s) => s.loading);
  const hover = useWorld((s) => s.hover), selected = useWorld((s) => s.selected);
  const jobs = useWorld((s) => s.jobs);
  const sum = useMemo(() => summarize(workers, jobs), [workers, jobs]);
  const small = useMemo(() => typeof innerWidth === "number" && innerWidth < 700, []);
  const tip = useRef(), wrap = useRef();
  const { setReduced, setHover, select } = useWorld.getState();
  useEffect(() => {
    const mq = matchMedia("(prefers-reduced-motion: reduce)"), on = () => setReduced(mq.matches);
    on(); mq.addEventListener("change", on);
    return () => mq.removeEventListener("change", on);
  }, [setReduced]);
  const move = (e) => { if (tip.current) tip.current.style.transform = `translate(${e.clientX + 14}px,${e.clientY + 14}px)`; };
  const h = Info({ item: hover, workers }), s = Info({ item: selected, workers });
  const items = [{ type: "building", id: "quarters", label: "Sleeping quarters" }, ...workers.map((w, i) => ({ type: "building", id: `r${i}`, label: roomLabel(w.kind) })), ...taskBots(workers).map((b) => ({ type: "worker", id: b.id, label: persona(b.w.name, workers) + (b.task ? ` (${b.task.replaceAll("_", " ")})` : "") }))];
  const town = useMemo(() => buildTown(workers.length, true), [workers.length]);
  const frame = useMemo(() => makeFrame(town), [town]);
  // where the camera flies for each room, bot (its own room) and the sleeping hall
  const focus = useMemo(() => {
    const at = (r) => [wx(frame, r.x + r.w / 2), topY(r.z) + 0.8, wz(frame, r.y + r.d / 2), r.w + r.d], out = { quarters: at(town.quarters) };
    workers.forEach((w, i) => { out[`r${i}`] = at(town.rooms[i]); });
    taskBots(workers).forEach((b) => { out[`w:${b.id}`] = at(town.rooms[b.i]); });
    return out;
  }, [town, frame, workers]);

  const [dpr, setDpr] = useState(small ? 1 : Math.min(1.5, typeof window === "undefined" ? 1 : window.devicePixelRatio || 1)); // drops to 1 when the frame rate sags
  const home = useMemo(() => [0, topY(town.quarters.z), 0], [town]); // the frame is centred on the town, so the default view is its middle
  return (
    <div className="world" ref={wrap} onPointerMove={move}>
      <Boundary onFail={onFail}>
        <Canvas orthographic shadows={!small} dpr={dpr} camera={{ position: [34, 28, 34], zoom: 12, near: -300, far: 600 }} gl={{ antialias: true }}
          onPointerMissed={() => select(null)} aria-label="Isometric voxel worker island">
          <PerformanceMonitor onDecline={() => setDpr(1)} onIncline={() => setDpr(Math.min(1.5, window.devicePixelRatio || 1))} />
          <Rig ext={frame.ext} focus={focus} home={home} />
          <OrbitControls makeDefault enableDamping minPolarAngle={0.5} maxPolarAngle={1.25} minZoom={6} maxZoom={90} />
          {workers.length > 0 && <Scene small={small} town={town} frame={frame} />}
        </Canvas>
      </Boundary>
      <div className="world-tools" role="toolbar" aria-label="Camera">
        <button onClick={() => api.zoomBy(1.25)} aria-label="Zoom in">+</button>
        <button onClick={() => api.zoomBy(0.8)} aria-label="Zoom out">−</button>
        <button onClick={() => api.reset()} aria-label="Reset camera">⌂</button>
        <button onClick={() => (document.fullscreenElement ? document.exitFullscreen() : wrap.current?.requestFullscreen?.())} aria-label="Fullscreen">⛶</button>
      </div>
      {!loading && (
        <div className="world-hud" role="status" aria-label="Production summary">
          <span>Working <b>{sum.working}</b></span><span>Idle <b>{sum.idle}</b></span><span>Asleep <b>{sum.asleep}</b></span>
          <span>Queued <b>{sum.queued}</b></span>
          {(sum.down > 0 || sum.dead > 0) && <Link className="alert" href="/workers">{sum.down > 0 && `${sum.down} down`}{sum.down > 0 && sum.dead > 0 && ", "}{sum.dead > 0 && `${sum.dead} need attention`}</Link>}
        </div>
      )}
      {sum.recent.length > 0 && (
        <ol className="world-feed" aria-label="Recent activity">
          {sum.recent.map((r) => <li key={r.name}><b>{r.name}</b> {r.status === "done" ? "finished" : r.status} <i>{r.role}</i> {ago(r.ago)}</li>)}
        </ol>
      )}
      <ul className="world-list" aria-label="Places and workers">
        {items.map((it) => (
          <li key={it.type + it.id}><button onMouseEnter={() => setHover(it)} onMouseLeave={() => setHover(null)} onFocus={() => setHover(it)} onBlur={() => setHover(null)} onClick={() => select(it)}>{it.label}</button></li>
        ))}
      </ul>
      {loading && <p className="world-note" role="status">Loading workers…</p>}
      {!loading && !workers.length && <p className="world-note">No workers have checked in yet.</p>}
      {h && !(selected && hover.type === selected.type && hover.id === selected.id) && <div className="world-tip" ref={tip} role="tooltip"><b>{h.title}</b>{h.body}</div>}
      {s && (
        <aside className="world-panel" aria-live="polite">
          <button className="x" onClick={() => select(null)} aria-label="Close">×</button>
          <h2>{s.title}</h2>{s.body}
          <Link href={s.href}>Open in dashboard</Link>
        </aside>
      )}
    </div>
  );
}
