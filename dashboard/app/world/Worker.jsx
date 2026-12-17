"use client";
import { useEffect, useMemo, useRef } from "react";
import { useFrame } from "@react-three/fiber";
import * as THREE from "three";
import { findPath, key } from "../../lib/town.mjs";
import { topY, wx, wz } from "./groundData.mjs";
import { faceTexture } from "./faces";
import { api, useWorld } from "./store";

const FRONT = Math.PI / 4; // faces the camera
const WHITE = "#f1efe9", SHADE = "#cfc9bd";

// Offsets for each animation state at time t.
function pose(anim, t) {
  const s = Math.sin;
  switch (anim) {
    case "working": return { y: Math.abs(s(t * 6)) * 0.05, rx: s(t * 6) * 0.05, ant: s(t * 6) * 0.3 };
    case "typing": return { y: Math.abs(s(t * 14)) * 0.04, rx: 0.12 + s(t * 14) * 0.03, ant: s(t * 3) * 0.2 };
    case "reading": return { y: 0, rx: 0.2 + s(t * 0.8) * 0.04, ry: s(t * 0.7) * 0.25, ant: 0 };
    case "reviewing": return { y: 0, rx: 0.05, ry: s(t * 1.6) * 0.45, ant: s(t * 1.6) * 0.2 };
    case "processing": return { y: s(t * 2.4) * 0.04, rz: s(t * 5) * 0.04, ant: t * 4 };
    case "waiting": return { y: 0, ry: s(t * 1.2) * 0.2, ant: s(t * 1.2) * 0.4 };
    case "celebrating": return { y: Math.abs(s(t * 7)) * 0.45, rz: s(t * 7) * 0.12, ant: s(t * 14) * 0.5 };
    case "sleeping": return { y: -0.05 + s(t * 1.1) * 0.02, rx: 0.35, ant: 0 };
    case "error": return { y: 0, rz: s(t * 28) * 0.07, ant: s(t * 20) * 0.5 };
    case "walking": return { y: Math.abs(s(t * 9)) * 0.22, rz: s(t * 9) * 0.06, ant: s(t * 9) * 0.3 };
    default: return { y: s(t * 1.7) * 0.025, ry: s(t * 0.5) * 0.3, ant: s(t * 0.9) * 0.15 }; // idle
  }
}

const PREP = 0.4, AIR = 0.5, LAND = 0.15, BLOCK = 0.9;
const LAMP = { working: "#3ddc84", waiting: "#ff9f43", idle: "#ffc233", sleeping: "#6b7280", error: "#ff4d4d" };
const lampOf = (w, look) => (
  w.state === "working" ? LAMP.working
    : w.state === "down" || look.anim === "error" ? LAMP.error
    : w.state === "waiting" ? LAMP.waiting
    : look.asleep ? LAMP.sleeping
    : LAMP.idle
);

export default function Worker({ id, w, look, home, hue, town, frame, roomCells, still }) {
  const root = useRef(), body = useRef(), ant = useRef(), face = useRef(), lamp = useRef();
  const pos = useRef(null);
  const tex = useMemo(() => faceTexture(look.face), [look.face]);
  const accent = useMemo(() => `hsl(${hue}, 92%, 54%)`, [hue]);
  const lampColor = lampOf(w, look), working = w.state === "working", waiting = w.state === "waiting", errored = w.state === "down" || look.anim === "error";
  const hovered = useWorld((s) => s.hover?.type === "worker" && s.hover.id === id);
  const selected = useWorld((s) => s.selected?.type === "worker" && s.selected.id === id);
  const set = useWorld.getState;
  useEffect(() => () => { delete api.pos[id]; delete api.bots[id]; }, [id]);

  useFrame((state, dt) => {
    const reduced = set().reduced, t = reduced ? 0 : state.clock.elapsedTime + hue;
    const cellOf = (x, y) => town.cells.get(key(Math.round(x), Math.round(y)));
    const hAt = (x, z) => topY(cellOf(x, z)?.z ?? 0);
    const jumpy = (a, b) => a && b && Math.abs(hAt(b[0], b[1]) - hAt(a[0], a[1])) > 0.1;
    const others = () => Object.entries(api.pos).filter(([k]) => k !== id).map(([, o]) => o);
    if (!pos.current) pos.current = { x: home[0], z: home[1], y: topY(cellOf(home[0], home[1])?.z ?? 0), yaw: FRONT, route: [], goal: key(...home), stroll: null, next: t + 4 + (hue % 7), wait: 0, jump: null };
    const p = pos.current, calm = (look.anim === "idle" || look.anim === "waiting") && !reduced;
    // an idle bot now and then wanders to another block of its own room, then goes back (never onto a block someone stands on)
    if (calm && !p.route.length && t > p.next && roomCells.length > 1) {
      const pick = roomCells[(Math.floor(t * 7) + hue) % roomCells.length];
      p.stroll = p.stroll || others().some((o) => Math.hypot(o.x - pick[0], o.z - pick[1]) < BLOCK) ? null : pick;
      p.next = t + 5 + (hue % 5);
    }
    if (!calm) p.stroll = null;
    const aim = still ? [Math.round(p.x), Math.round(p.z)] : p.stroll || home, goal = key(...aim);
    if (goal !== p.goal && !p.jump) { // new target: plan the walk over the trails
      p.goal = goal;
      p.route = reduced ? [] : findPath(town.cells, [Math.round(p.x), Math.round(p.z)], aim) || [];
      if (reduced || !p.route.length) { p.x = aim[0]; p.z = aim[1]; }
    }
    let phase = null, squash = 1, walking = false;
    if (p.jump) { // on uneven ground the bot stops, crouches, leaps in an arc and lands with a squash
      const j = p.jump; j.t += dt;
      if (j.t < PREP) { phase = "prep"; squash = 1 - 0.22 * Math.sin((j.t / PREP) * Math.PI / 2); }
      else if (j.t < PREP + AIR) {
        phase = "air"; const u = (j.t - PREP) / AIR;
        p.x = j.x0 + (j.tx - j.x0) * u; p.z = j.z0 + (j.tz - j.z0) * u;
        p.y = j.y0 + (j.y1 - j.y0) * u + 4 * j.h * u * (1 - u);
        squash = 1 + 0.08 * Math.sin(u * Math.PI);
      } else {
        if (!j.done) { p.x = j.tx; p.z = j.tz; p.y = j.y1; p.route.shift(); j.done = true; }
        const l = (j.t - PREP - AIR) / LAND;
        if (l < 1) { phase = "land"; squash = 1 - 0.2 * Math.sin(l * Math.PI); } else p.jump = null;
      }
    } else if (p.route[0] && !reduced) {
      const next = p.route[0], dx = next[0] - p.x, dz = next[1] - p.z, dist = Math.hypot(dx, dz);
      // collision: wait when another bot is just ahead; after a pause go round it, after a long one squeeze past
      const ahead = others().some((o) => (o.x - p.x) * dx + (o.z - p.z) * dz > 0 && Math.hypot(o.x - (p.x + (dx / dist) * 0.5), o.z - (p.z + (dz / dist) * 0.5)) < BLOCK);
      if (ahead && p.wait < 6) {
        p.wait += dt;
        if (p.wait > 1.2 + (hue % 5) * 0.3 && !p.rerouted) {
          p.rerouted = true;
          const avoid = new Set(others().map((o) => key(Math.round(o.x), Math.round(o.z))));
          const alt = findPath(town.cells, [Math.round(p.x), Math.round(p.z)], aim, avoid);
          if (alt.length) p.route = alt;
        }
        const want = Math.atan2(dx, dz), d = Math.atan2(Math.sin(want - p.yaw), Math.cos(want - p.yaw));
        p.yaw += d * Math.min(1, dt * 8);
      } else {
        p.wait = 0; p.rerouted = false;
        if (dist <= 1.01 && jumpy([Math.round(p.x), Math.round(p.z)], next)) {
          const y1 = hAt(next[0], next[1]);
          p.jump = { t: 0, x0: p.x, z0: p.z, y0: p.y, y1, tx: next[0], tz: next[1], h: 0.45 + Math.abs(y1 - p.y) * 0.7 };
          p.yaw = Math.atan2(dx, dz);
        } else {
          walking = true;
          const slow = p.route.length > 1 && jumpy(next, p.route[1]) ? 0.55 : 1, step = 2.6 * dt * slow; // ease off before a jump
          if (dist <= step) { p.x = next[0]; p.z = next[1]; p.route.shift(); }
          else { p.x += (dx / dist) * step; p.z += (dz / dist) * step; p.yaw = Math.atan2(dx, dz); }
        }
      }
    }
    if (!p.jump && !walking && !p.route.length) { // resting: the picked bot turns to face the camera as you orbit; the others settle to the default front
      const want = selected ? Math.atan2(state.camera.position.x - wx(frame, p.x), state.camera.position.z - wz(frame, p.z)) : FRONT;
      const d = Math.atan2(Math.sin(want - p.yaw), Math.cos(want - p.yaw));
      p.yaw += d * Math.min(1, dt * (selected ? 8 : 6));
    }
    if (!p.jump) p.y += (hAt(p.x, p.z) - p.y) * Math.min(1, dt * 12);
    const o = phase === "prep" ? { rx: 0.35, ant: 0.2 } : phase === "air" ? { rx: -0.2, ant: -0.7 } : phase === "land" ? { rx: 0.15, ant: 0.5 } : pose(walking ? "walking" : look.anim, t);
    const moving = walking || phase;
    (api.pos[id] ||= { x: 0, z: 0 }).x = p.x; api.pos[id].z = p.z;
    root.current.position.set(wx(frame, p.x), p.y + 0.05 + (o.y || 0), wz(frame, p.z));
    (api.bots[id] ||= new THREE.Vector3()).set(wx(frame, p.x), p.y + 0.6, wz(frame, p.z)); // camera follow target, without the hop
    root.current.rotation.y = p.yaw + (moving ? 0 : o.ry || 0);
    body.current.rotation.set(o.rx || 0, 0, o.rz || 0);
    body.current.scale.y = squash;
    ant.current.rotation.z = o.ant || 0;
    // status light on the antenna tip: blinks green while working, pulses amber when waiting, blinks red on error, steady amber idle, dim grey asleep
    lamp.current.emissiveIntensity = reduced ? 0.5
      : working ? (Math.sin(t * 7) > 0 ? 2.1 : 0.15)
      : errored ? (Math.sin(t * 9) > 0 ? 2.0 : 0.2)
      : waiting ? (0.4 + 0.9 * (0.5 + 0.5 * Math.sin(t * 4)))
      : look.asleep ? 0.15 : 0.55;
    // idle blink
    face.current.scale.y = look.anim === "idle" && !reduced && Math.sin(t * 0.9) > 0.985 ? 0.1 : 1;
  });

  const over = (e) => { e.stopPropagation(); set().setHover({ type: "worker", id }); };
  const click = (e) => { if (e.delta > 5) return; e.stopPropagation(); set().select({ type: "worker", id }); };
  return (
    <group ref={root} onPointerOver={over} onPointerOut={() => set().setHover(null)} onClick={click}>
      {(hovered || selected) && <mesh position={[0, 0.02, 0]} rotation-x={-Math.PI / 2}><ringGeometry args={[0.55, 0.7, 24]} /><meshBasicMaterial color={selected ? "#ffd84a" : "#ffffff"} /></mesh>}
      <mesh position={[0, 0.01, 0]} rotation-x={-Math.PI / 2}><circleGeometry args={[0.5, 16]} /><meshBasicMaterial color="#000" transparent opacity={0.2} /></mesh>
      <group ref={body} position={[0, 0.1, 0]}>
        <mesh position={[0, 0.5, 0]} castShadow><boxGeometry args={[0.9, 0.8, 0.8]} /><meshStandardMaterial color={WHITE} flatShading /></mesh>
        {/* shell detail: corner posts, top lid with seams, base plate, accent trim */}
        {[[-1, -1], [1, -1], [-1, 1], [1, 1]].map(([sx, sz]) => <mesh key={`${sx}${sz}`} position={[sx * 0.445, 0.5, sz * 0.395]}><boxGeometry args={[0.04, 0.82, 0.04]} /><meshStandardMaterial color={SHADE} flatShading /></mesh>)}
        <mesh position={[0, 0.9, 0]}><boxGeometry args={[0.94, 0.06, 0.84]} /><meshStandardMaterial color={SHADE} flatShading /></mesh>
        <mesh position={[0, 0.935, 0]}><boxGeometry args={[0.78, 0.03, 0.68]} /><meshStandardMaterial color="#f7f4ee" flatShading /></mesh>
        <mesh position={[0, 0.955, 0]}><boxGeometry args={[0.04, 0.012, 0.68]} /><meshStandardMaterial color={SHADE} flatShading /></mesh>
        <mesh position={[0, 0.955, 0]}><boxGeometry args={[0.78, 0.012, 0.04]} /><meshStandardMaterial color={SHADE} flatShading /></mesh>
        <mesh position={[0, 0.12, 0]}><boxGeometry args={[0.94, 0.06, 0.84]} /><meshStandardMaterial color="#8e8a96" flatShading /></mesh>
        <mesh position={[0, 0.2, 0.402]}><boxGeometry args={[0.7, 0.03, 0.03]} /><meshStandardMaterial color={accent} flatShading /></mesh>
        {/* visor: dark bezel and glass behind the LED face, with a highlight */}
        <mesh position={[0, 0.52, 0.41]}><boxGeometry args={[0.76, 0.52, 0.04]} /><meshStandardMaterial color="#14171f" flatShading /></mesh>
        <mesh ref={face} position={[0, 0.52, 0.432]}><planeGeometry args={[0.68, 0.43]} /><meshBasicMaterial map={tex} toneMapped={false} /></mesh>
        <mesh position={[-0.27, 0.66, 0.435]}><boxGeometry args={[0.14, 0.025, 0.004]} /><meshBasicMaterial color="#ffffff" transparent opacity={0.35} /></mesh>
        {/* side pads: dark socket, orange button, lighter cap */}
        {[-1, 1].map((s) => <group key={s} position={[s * 0.45, 0.5, 0]}>
          <mesh position={[s * 0.01, 0, 0]}><boxGeometry args={[0.06, 0.38, 0.38]} /><meshStandardMaterial color="#2a2e38" flatShading /></mesh>
          <mesh position={[s * 0.05, 0, 0]}><boxGeometry args={[0.07, 0.3, 0.3]} /><meshStandardMaterial color={accent} flatShading /></mesh>
          <mesh position={[s * 0.09, 0.04, 0.02]}><boxGeometry args={[0.03, 0.14, 0.14]} /><meshStandardMaterial color="#ffd9a0" emissive={accent} emissiveIntensity={0.3} flatShading /></mesh>
        </group>)}
        {/* back: vent plate with a slot and a status light */}
        <mesh position={[0, 0.5, -0.405]}><boxGeometry args={[0.5, 0.3, 0.03]} /><meshStandardMaterial color="#a8a4b0" flatShading /></mesh>
        <mesh position={[0, 0.5, -0.42]}><boxGeometry args={[0.38, 0.1, 0.02]} /><meshStandardMaterial color="#3a3f4f" flatShading /></mesh>
        <mesh position={[0.18, 0.7, -0.41]}><boxGeometry args={[0.06, 0.06, 0.02]} /><meshStandardMaterial color="#7dff9a" emissive="#7dff9a" emissiveIntensity={0.8} flatShading /></mesh>
        <group ref={ant} position={[0, 0.96, 0]}>
          <mesh position={[0, 0.03, 0]}><boxGeometry args={[0.2, 0.06, 0.2]} /><meshStandardMaterial color="#2a2e38" flatShading /></mesh>
          <mesh position={[0, 0.2, 0]}><boxGeometry args={[0.07, 0.3, 0.07]} /><meshStandardMaterial color="#3a3f4f" flatShading /></mesh>
          <mesh position={[0, 0.42, 0]}><boxGeometry args={[0.2, 0.2, 0.2]} /><meshStandardMaterial ref={lamp} color={lampColor} emissive={lampColor} emissiveIntensity={0.5} flatShading /></mesh>
          <mesh position={[-0.04, 0.48, 0.06]}><boxGeometry args={[0.07, 0.06, 0.07]} /><meshBasicMaterial color="#fff6e0" /></mesh>
        </group>
      </group>
      {[-0.25, 0.25].map((x) => <group key={x} position={[x, 0.08, 0.02]}><mesh><boxGeometry args={[0.24, 0.16, 0.34]} /><meshStandardMaterial color="#3a3f4f" flatShading /></mesh><mesh position={[0, -0.05, 0.03]}><boxGeometry args={[0.26, 0.05, 0.4]} /><meshStandardMaterial color="#20232b" flatShading /></mesh></group>)}
    </group>
  );
}
