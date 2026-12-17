"use client";
import { useEffect, useMemo } from "react";
import * as THREE from "three";
import { mergeGeometries } from "three/examples/jsm/utils/BufferGeometryUtils.js";
import { Voxels, WaterTiles, Fall, HeroTree, Puffs } from "./Island";
import { Box, Prop } from "./props";
import { groundData } from "./groundData.mjs";
import { useWorld } from "./store";

const WALL_SCALE = { board: 0.55, frames: 0.33, monitors: 0.33, screen: 0.38 };
const SCALE = { multimon: 0.8, tablet: 0.85, desk: 0.62, shelf: 0.9, cabinet: 0.9, rack: 0.9, screen: 0.38, table: 0.62, seat: 1, crystal: 1, rock: 1 };

// Crystal cluster or boulders for cave rooms.
function Rubble({ t, color }) {
  return t === "crystal"
    ? <><Box p={[0.2, 0, 0.3]} s={[0.22, 0.8, 0.22]} c={color || "#c79bff"} glow /><Box p={[0.55, 0, 0.5]} s={[0.18, 0.5, 0.18]} c="#7fe3ff" glow /><Box p={[0.4, 0, 0.1]} s={[0.16, 0.4, 0.16]} c="#ff9bd2" glow /></>
    : <><Box p={[0.15, 0, 0.2]} s={[0.6, 0.35, 0.5]} c="#9a948a" /><Box p={[0.5, 0, 0.5]} s={[0.35, 0.22, 0.35]} c="#7a756c" /></>;
}

function hit(rooms, wallH) { // one merged invisible mesh per room: floor and back walls, so bots standing inside stay clickable
  const geos = rooms.map((c) => { const g = new THREE.BoxGeometry(1, 0.3, 1); g.translate(c.x, c.h - 0.05, c.z); return g; });
  return geos.length ? mergeGeometries(geos) : null;
}

export default function Ground({ town, frame, owners, busyRooms, bedColors }) {
  const key = owners.map((o) => `${o.floor}${o.hue}`).join("|");
  const data = useMemo(() => groundData(town, frame, owners), [town, frame, key]); // eslint-disable-line react-hooks/exhaustive-deps
  const hits = useMemo(() => [...data.rooms].map(([room, cells]) => ({ id: room === "quarters" ? "quarters" : `r${room}`, cells, geo: hit(cells) })), [data]);
  useEffect(() => () => hits.forEach((h) => h.geo?.dispose()), [hits]);
  const st = useWorld.getState;
  const on = (id) => ({
    onPointerOver: (e) => { e.stopPropagation(); st().setHover({ type: "building", id }); },
    onPointerOut: () => st().setHover(null),
    onClick: (e) => { if (e.delta > 5) return; e.stopPropagation(); st().select({ type: "building", id }); },
  });
  const hover = useWorld((s) => s.hover), selected = useWorld((s) => s.selected);
  const lit = () => null; // no floor highlight on hover or click: the side panel and camera show the selection
  const roomId = (r) => (r === "quarters" ? "quarters" : `r${r}`);
  return (
    <>
      <Voxels items={data.dirt} shadow={false} receive /><Voxels items={data.floors} receive /><Voxels items={data.grass} receive />
      <Voxels items={data.walls} receive /><Voxels items={data.solid} receive /><Voxels items={data.peaks} receive /><Voxels items={data.vines} shadow={false} receive /><Voxels items={data.sway} sway receive />
      <Voxels items={data.glow} shadow={false} mat={{ emissive: "#ffd84a", emissiveIntensity: 0.9 }} dayGlow={0.45} nightGlow={2.6} /><Voxels items={data.pool} shadow={false} mat={{ emissive: "#ffb257", emissiveIntensity: 1.4, transparent: true, opacity: 0, depthWrite: false, blending: THREE.AdditiveBlending }} nightOpacity={0.26} /><Voxels items={data.lit} shadow={false} mat={{ emissive: "#ffcf6a" }} nightGlow={1.8} />
      <WaterTiles tiles={data.water} />
      {data.falls.map((f, i) => <group key={i}><Fall at={[f.x, f.y, f.z]} axis={f.axis} len={f.len} w={f.w} speed={f.speed} /><Puffs at={[f.x, f.y + 0.1, f.z]} count={8} rise={1.1} color="#d8f2ff" size={0.4 * f.w} spread={0.5 * f.w} speed={0.5} /></group>)}
      {data.hero && <HeroTree at={data.hero.p} />}
      {data.beds.map((b) => {
        const color = bedColors?.[b.i] || owners[b.i]?.color || "#8b7bd8";
        return (
          <group key={`bed${b.i}`} position={b.p} {...on("quarters")}>
            <Box p={[-0.42, 0, -0.42]} s={[0.84, 0.18, 0.84]} c={color} /><Box p={[-0.36, 0.18, -0.36]} s={[0.3, 0.1, 0.55]} c="#fffaf0" />
          </group>
        );
      })}
      {data.props.map((p, i) => {
        const s = (p.wall ? WALL_SCALE[p.t] : SCALE[p.t]) ?? 0.75, id = roomId(p.room);
        return (
          <group key={i} position={[p.p[0] + (p.wall ? 0.05 : 0.12), p.p[1] - 0.12, p.p[2] + (p.wall ? 0 : 0.12)]} scale={s} {...on(id)}>
            {p.t === "crystal" || p.t === "rock" ? <Rubble t={p.t} color={p.color} /> : <Prop t={p.t} x={0} z={0} c={p.t === "desk" ? null : undefined} busy={busyRooms.has(p.room)} />}
          </group>
        );
      })}
      {hits.map((h) => h.geo && (
        <group key={h.id}>
          <mesh geometry={h.geo} {...on(h.id)}><meshBasicMaterial transparent opacity={0} depthWrite={false} /></mesh>
          {lit(h.id) && <mesh geometry={h.geo} position={[0, 0.12, 0]}><meshBasicMaterial color={lit(h.id)} transparent opacity={0.4} depthWrite={false} /></mesh>}
        </group>
      ))}
    </>
  );
}
