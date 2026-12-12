"use client";
import { useRef } from "react";
import { useFrame } from "@react-three/fiber";
import * as THREE from "three";
import { useWorld } from "./store";

// One shared unit cube and a material per colour: ~600 small meshes stay cheap.
const UNIT = new THREE.BoxGeometry(1, 1, 1), mats = new Map();
const mat = (c, glow) => {
  const k = c + (glow ? "!" : "");
  if (!mats.has(k)) mats.set(k, new THREE.MeshStandardMaterial({ color: c, flatShading: true, emissive: glow ? c : "#000000", emissiveIntensity: glow ? 0.9 : 0 }));
  return mats.get(k);
};
export const disposeShared = () => { UNIT.dispose(); mats.forEach((m) => m.dispose()); mats.clear(); };
export const Box = ({ p, s, c, glow, cast }) => (
  <mesh geometry={UNIT} material={mat(c, glow)} position={[p[0] + s[0] / 2, p[1] + s[1] / 2, p[2] + s[2] / 2]} scale={s} castShadow={cast} receiveShadow />
);
const WH = 2.4;
export const F = 0.12; // floor top
const WOOD = "#b97a45", DARK = "#2b3040", STEEL = "#8a8f9c";

function Bars({ x, z, busy, colors = ["#2bb5a5", "#f2c14e", "#e0584a", "#4a90d9"] }) {
  const refs = [useRef(), useRef(), useRef(), useRef()];
  useFrame((s) => refs.forEach((r, i) => { if (r.current) r.current.scale.y = useWorld.getState().reduced ? 0.6 : 0.5 + 0.4 * Math.abs(Math.sin(s.clock.elapsedTime * (busy ? 1.2 : 0.3) + i * 1.3)); }));
  return (
    <>
      <Box p={[x, 0.9, z]} s={[2.6, 1.3, 0.06]} c={DARK} />
      {refs.map((r, i) => <group key={i} position={[x + 0.25 + i * 0.6, 1.05, z + 0.04]}><group ref={r}><Box p={[0, 0, 0]} s={[0.35, 1, 0.04]} c={colors[i]} glow /></group></group>)}
    </>
  );
}
function Beacon({ x, z }) {
  const r = useRef();
  useFrame((s) => { if (r.current) r.current.visible = useWorld.getState().reduced || Math.sin(s.clock.elapsedTime * 3) > 0; });
  return <group ref={r}><Box p={[x, WH + 0.25, z]} s={[0.25, 0.25, 0.25]} c="#ff4040" glow /></group>;
}

// Prop library. Positions are the min corner in cell units inside the building; wall pieces use x/z = -0.3.
export function Prop({ t, x, z, c, busy }) {
  const col = c || "#e0584a", screen = busy ? col : "#47506a";
  switch (t) {
    case "desk": return (<><Box p={[x, F, z]} s={[1.5, 0.7, 0.7]} c={c || WOOD} /><Box p={[x + 0.45, F + 0.7, z + 0.15]} s={[0.6, 0.4, 0.05]} c={DARK} /><Box p={[x + 0.5, F + 0.75, z + 0.2]} s={[0.5, 0.3, 0.02]} c={screen} glow={busy} /><Box p={[x + 0.1, F + 0.7, z + 0.35]} s={[0.3, 0.03, 0.25]} c="#fffdf6" /></>);
    case "table": return <Box p={[x, F, z]} s={[1.4, 0.55, 0.8]} c={c || WOOD} />;
    case "shelf": return (<><Box p={[x, F, z]} s={[0.45, 1.9, 1.4]} c="#8a552c" />{[0, 1, 2, 3, 4].map((i) => <Box key={i} p={[x + 0.25, F + 0.2 + (i % 3) * 0.55, z + 0.08 + i * 0.26]} s={[0.12, 0.4, 0.2]} c={["#e0584a", "#4a90d9", "#f2c14e", "#58c73f", "#b86fd9"][i]} />)}</>);
    case "board": return (<><Box p={[x, 0.9, z]} s={[1.7, 1.1, 0.06]} c={c || "#3b82c4"} />{[0, 1, 2].map((i) => <Box key={i} p={[x + 0.15 + i * 0.5, 1.25 + (i % 2) * 0.3, z + 0.06]} s={[0.35, 0.3, 0.02]} c={["#fff2a0", "#ffb3cf", "#b8f0c8"][i]} />)}</>);
    case "tablet": return (<>{/* big drawing tablet on a stand: a manga page with panels and a stylus */}
      <Box p={[x + 0.4, F + 0.18, z]} s={[0.9, 0.36, 0.5]} c="#3a3f4a" />
      <Box p={[x + 0.4, F + 0.5, z - 0.05]} s={[0.95, 0.06, 0.62]} c="#20232b" />
      <Box p={[x + 0.4, F + 0.55, z - 0.05]} s={[0.86, 0.02, 0.54]} c="#fffdf6" />
      {[[-0.22, -0.14, 0.36, 0.2], [0.18, -0.14, 0.4, 0.2], [-0.12, 0.12, 0.6, 0.22], [0.3, 0.12, 0.2, 0.22]].map(([a, b, w, d], i) => <Box key={i} p={[x + 0.4 + a, F + 0.58, z - 0.05 + b]} s={[w, 0.015, d]} c={["#f3d7e6", "#d7e6f3", "#2b2b35", "#fff3c4"][i]} />)}
      <Box p={[x + 0.75, F + 0.6, z + 0.2]} s={[0.05, 0.04, 0.3]} c="#e8e8f0" />
    </>);
    case "multimon": return (<>{/* desk with a wide three-screen editing setup */}
      <Box p={[x + 0.5, F + 0.4, z]} s={[1.3, 0.06, 0.6]} c="#3a3f4a" />
      <Box p={[x + 0.05, F + 0.2, z]} s={[0.08, 0.4, 0.5]} c="#2a2e38" /><Box p={[x + 0.95, F + 0.2, z]} s={[0.08, 0.4, 0.5]} c="#2a2e38" />
      {[[-0.02, 0.18, "#4cc9f0"], [0.5, 0.3, "#f7b267"], [1.02, 0.18, "#b388ff"]].map(([a, r, col], i) => <group key={i}><Box p={[x + a, F + 0.82, z - 0.12 + (i === 1 ? 0 : 0.05)]} s={[0.5, 0.36, 0.05]} c="#15171d" /><Box p={[x + a, F + 0.82, z - 0.06 + (i === 1 ? 0 : 0.05)]} s={[0.44, 0.3, 0.02]} c={col} /><Box p={[x + a, F + 0.55, z - 0.12]} s={[0.06, 0.2, 0.06]} c="#2a2e38" /></group>)}
      <Box p={[x + 0.5, F + 0.45, z + 0.15]} s={[0.5, 0.03, 0.16]} c="#e8e8f0" />
    </>);
    case "frames": return (<>{[0, 1, 2].map((i) => <Box key={i} p={[x + i * 0.75, 1.0 + (i % 2) * 0.2, z]} s={[0.6, 0.8, 0.05]} c={["#fffdf6", "#ffe3a0", "#cfe8ff"][i]} />)}<Box p={[x + 0.2, 1.1, z + 0.03]} s={[0.3, 0.3, 0.02]} c="#2b2b35" /><Box p={[x + 0.95, 1.3, z + 0.03]} s={[0.25, 0.4, 0.02]} c="#2b2b35" /><Box p={[x + 1.6, 1.1, z + 0.03]} s={[0.3, 0.2, 0.02]} c="#2b2b35" /></>);
    case "easel": return (<><Box p={[x, F, z]} s={[0.08, 1.4, 0.08]} c={WOOD} /><Box p={[x + 0.7, F, z]} s={[0.08, 1.4, 0.08]} c={WOOD} /><Box p={[x + 0.1, F + 0.5, z + 0.05]} s={[0.6, 0.8, 0.05]} c={c || "#fffdf6"} /></>);
    case "paints": return (<><Box p={[x, F, z]} s={[0.9, 0.5, 0.6]} c={WOOD} />{["#e0584a", "#f2c14e", "#4a90d9", "#58c73f"].map((k, i) => <Box key={i} p={[x + 0.1 + i * 0.2, F + 0.5, z + 0.2]} s={[0.15, 0.1, 0.15]} c={k} />)}</>);
    case "mic": return (<><Box p={[x, F, z]} s={[0.4, 0.05, 0.4]} c={DARK} /><Box p={[x + 0.17, F, z + 0.17]} s={[0.06, 1.1, 0.06]} c={DARK} /><Box p={[x + 0.07, F + 1.1, z + 0.07]} s={[0.26, 0.26, 0.26]} c={busy ? "#ff4040" : "#5a6074"} glow={busy} /></>);
    case "speaker": return (<><Box p={[x, F, z]} s={[0.5, 0.9, 0.45]} c={DARK} /><Box p={[x + 0.1, F + 0.15, z + 0.45]} s={[0.3, 0.3, 0.03]} c="#7a8190" /></>);
    case "foam": return (<>{[0, 1, 2, 3].map((i) => <Box key={i} p={[x, 0.6 + (i % 2) * 0.55, z + i * 0.35]} s={[0.12, 0.45, 0.3]} c={i % 2 ? "#7b6a94" : "#5d4d78"} />)}</>);
    case "rack": return (<><Box p={[x, F, z]} s={[0.7, 1.6, 0.6]} c={DARK} />{[0, 1, 2, 3].map((i) => <Box key={i} p={[x + 0.1, F + 0.25 + i * 0.35, z + 0.6]} s={[0.5, 0.08, 0.02]} c={busy ? "#58c73f" : "#3a5a3a"} glow={busy} />)}</>);
    case "monitors": return (<>{[0, 1, 2].map((i) => <group key={i}><Box p={[x + i * 1.0, 0.85, z]} s={[0.9, 0.7, 0.06]} c="#12151f" /><Box p={[x + i * 1.0 + 0.05, 0.9, z + 0.08]} s={[0.8, 0.6, 0.02]} c={busy ? [col, "#58c73f", "#4a90d9"][i] : DARK} glow={busy} /></group>)}</>);
    case "screen": return <Box p={[x, 0.8, z]} s={[2.6, 1.4, 0.06]} c={busy ? "#cfe8ff" : "#e8e8e8"} glow={busy} />;
    case "seat": return (<><Box p={[x, F, z]} s={[0.5, 0.4, 0.5]} c="#c0392b" /><Box p={[x, F + 0.4, z]} s={[0.5, 0.45, 0.12]} c="#c0392b" /></>);
    case "dish": return (<><Box p={[x + 0.25, WH + 0.2, z + 0.25]} s={[0.1, 0.5, 0.1]} c="#e9eef2" /><Box p={[x, WH + 0.7, z]} s={[0.6, 0.1, 0.6]} c={c || "#2bb5a5"} /></>);
    case "crate": return (<><Box p={[x, F, z]} s={[0.6, 0.6, 0.6]} c="#c58a52" /><Box p={[x + 0.1, F + 0.6, z + 0.05]} s={[0.5, 0.5, 0.5]} c="#b97a45" /></>);
    case "cabinet": return (<><Box p={[x, F, z]} s={[0.8, 1.3, 0.5]} c={c || STEEL} />{[0, 1, 2].map((i) => <Box key={i} p={[x + 0.1, F + 0.15 + i * 0.4, z + 0.5]} s={[0.6, 0.04, 0.02]} c="#5a6074" />)}</>);
    case "clapper": return (<><Box p={[x, F, z]} s={[0.5, 0.4, 0.5]} c={WOOD} /><Box p={[x, F + 0.4, z]} s={[0.5, 0.12, 0.5]} c="#12151f" /><Box p={[x + 0.05, F + 0.52, z + 0.05]} s={[0.12, 0.05, 0.4]} c="#fff" /></>);
    case "mailbox": return (<><Box p={[x, F, z]} s={[0.5, 0.6, 0.4]} c="#d63c3c" /><Box p={[x + 0.5, F + 0.4, z + 0.15]} s={[0.05, 0.3, 0.08]} c="#ffd84a" /></>);
    case "plant": return (<><Box p={[x, F, z]} s={[0.4, 0.5, 0.4]} c="#a0522d" /><Box p={[x - 0.05, F + 0.5, z - 0.05]} s={[0.5, 0.5, 0.5]} c="#2f9e44" /></>);
    case "lamp": return (<><Box p={[x, F, z]} s={[0.08, 1.0, 0.08]} c={DARK} /><Box p={[x - 0.1, F + 1.0, z - 0.1]} s={[0.28, 0.2, 0.28]} c="#ffe6a0" glow /></>);
    case "globe": return (<><Box p={[x + 0.2, F, z + 0.2]} s={[0.1, 0.4, 0.1]} c={WOOD} /><Box p={[x, F + 0.4, z]} s={[0.5, 0.5, 0.5]} c="#4a90d9" /></>);
    case "camera": return (<><Box p={[x + 0.2, F, z + 0.2]} s={[0.08, 0.9, 0.08]} c={DARK} /><Box p={[x, F + 0.9, z + 0.05]} s={[0.5, 0.35, 0.4]} c="#3a3f4f" /><Box p={[x + 0.5, F + 0.98, z + 0.15]} s={[0.2, 0.2, 0.2]} c={busy ? "#ff4040" : "#8a8f9c"} glow={busy} /></>);
    case "reel": return <Box p={[x, F, z]} s={[0.55, 0.1, 0.55]} c="#1b1f2a" />;
    case "flask": return (<><Box p={[x, F, z]} s={[0.3, 0.35, 0.3]} c="#7be0a0" /><Box p={[x + 0.08, F + 0.35, z + 0.08]} s={[0.14, 0.25, 0.14]} c="#d0f5e0" /></>);
    case "chart": return <Bars x={x} z={z} busy={busy} />;
    case "beacon": return <Beacon x={x} z={z} />;
    case "window": return <Box p={[x, 0.9, z]} s={[1, 0.8, 0.06]} c="#7ec8e3" />;
    default: return null;
  }
}

