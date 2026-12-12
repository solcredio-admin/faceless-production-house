"use client";
import { useLayoutEffect, useMemo, useRef } from "react";
import { useFrame } from "@react-three/fiber";
import * as THREE from "three";
import { rng } from "./rng.mjs";
import { useWorld } from "./store";
import { sky } from "./sky";

const PINK = ["#ff8fb5", "#f26b8a", "#f9a0c4", "#ff6f91", "#ffb3cf"];
const m4 = new THREE.Matrix4(), col = new THREE.Color(), v3 = new THREE.Vector3(), q0 = new THREE.Quaternion();

// One InstancedMesh: items = [{p:[x,y,z], s:[w,h,d], c:color}]. Remounts when the count changes.
// Trees and bushes lean and flutter in a wind: the offset grows with each voxel's height above the meadow, so roots stay put.
const wind = { t: { value: 0 }, base: { value: 1.25 } };
function swayShader(sh) {
  sh.uniforms.uT = wind.t; sh.uniforms.uBase = wind.base;
  sh.vertexShader = "uniform float uT; uniform float uBase;\n" + sh.vertexShader.replace("#include <project_vertex>", `
    vec4 mvPosition = vec4(transformed, 1.0);
    #ifdef USE_INSTANCING
      mvPosition = instanceMatrix * mvPosition;
    #endif
    float hgt = max(0., mvPosition.y - uBase), ph = mvPosition.x * .9 + mvPosition.z * .7;
    mvPosition.x += (sin(uT * 1.6 + ph) + .5 * sin(uT * 3.1 + ph * 2.)) * .045 * hgt;
    mvPosition.z += cos(uT * 1.3 + ph) * .035 * hgt;
    mvPosition = modelViewMatrix * mvPosition;
    gl_Position = projectionMatrix * mvPosition;`);
}
export function Voxels({ items, shadow = true, receive = false, mat = {}, sway = false, nightGlow = 0, dayGlow = 0, nightOpacity = 0 }) {
  const ref = useRef(), mref = useRef();
  useFrame(() => { if (!mref.current) return; if (nightGlow || dayGlow) mref.current.emissiveIntensity = dayGlow + nightGlow * sky.night; if (nightOpacity) mref.current.opacity = nightOpacity * sky.night; });
  useFrame((s) => { if (sway) wind.t.value = useWorld.getState().reduced ? 0 : s.clock.elapsedTime; });
  useLayoutEffect(() => {
    if (!ref.current || !items.length) return;
    items.forEach((it, i) => {
      m4.compose(v3.set(...it.p), q0, new THREE.Vector3(...it.s));
      ref.current.setMatrixAt(i, m4);
      ref.current.setColorAt(i, col.set(it.c));
    });
    ref.current.instanceMatrix.needsUpdate = true;
    ref.current.instanceColor.needsUpdate = true;
  }, [items]);
  if (!items.length) return null;
  return (
    <instancedMesh key={items.length} ref={ref} args={[null, null, items.length]} castShadow={shadow} receiveShadow={receive} frustumCulled={false}>
      <boxGeometry /><meshStandardMaterial ref={mref} flatShading {...mat} onBeforeCompile={sway ? swayShader : undefined} />
    </instancedMesh>
  );
}

// The big cherry tree: swaying canopy, falling petals.
export function HeroTree({ at }) {
  const g = useRef(), petals = useRef(), glow = useRef();
  const { trunk, leaves, drops } = useMemo(() => {
    const r = rng(5), trunk = [], leaves = [];
    for (let y = 0; y < 7; y++) { const w = y < 2 ? 1.2 : y < 5 ? 0.9 : 0.7; trunk.push({ p: [0, y + 0.5, 0], s: [w, 1, w], c: y % 2 ? "#3a3f6b" : "#2f3460" }); }
    trunk.push({ p: [1.0, 0.3, 0.4], s: [0.8, 0.6, 0.5], c: "#3a3f6b" }, { p: [-0.9, 0.3, -0.3], s: [0.6, 0.6, 0.8], c: "#2f3460" });
    for (const [bx, bz] of [[1.6, 0.4], [-1.5, 0.8], [0.5, -1.6], [-0.6, 1.7]]) trunk.push({ p: [bx, 5.2, bz], s: [2.4, 0.45, 0.45], c: "#3a3f6b" });
    for (let i = 0; i < 260; i++) {
      const a = r() * Math.PI * 2, d = Math.sqrt(r()) * 4.2, x = Math.cos(a) * d, z = Math.sin(a) * d;
      const top = 7.5 + Math.sqrt(Math.max(0, 1 - (d / 4.4) ** 2)) * 2.8, y = 4.6 + r() * (top - 4.6);
      leaves.push({ p: [x, y, z], s: [0.7 + r() * 0.8, 0.5 + r() * 0.6, 0.7 + r() * 0.8], c: PINK[Math.floor(r() * 5)] });
    }
    return { trunk, leaves, drops: Array.from({ length: 28 }, () => ({ x: (r() - 0.5) * 8, z: (r() - 0.5) * 8, y: r() * 8, v: 0.3 + r() * 0.4, o: r() * 6 })) };
  }, []);
  useFrame((s, dt) => {
    if (glow.current) glow.current.intensity = sky.night * 70;
    if (useWorld.getState().reduced) return;
    const t = s.clock.elapsedTime;
    g.current.rotation.z = Math.sin(t * 0.7) * 0.012; g.current.rotation.x = Math.cos(t * 0.5) * 0.008;
    drops.forEach((d, i) => {
      d.y -= d.v * dt; if (d.y < 0) d.y = 8;
      m4.makeTranslation(d.x + Math.sin(t + d.o) * 0.6, d.y, d.z + Math.cos(t * 0.8 + d.o) * 0.6);
      m4.scale(v3.set(0.14, 0.05, 0.1));
      petals.current.setMatrixAt(i, m4);
    });
    petals.current.instanceMatrix.needsUpdate = true;
  });
  return (
    <group position={at} scale={2}>
      <pointLight ref={glow} position={[0, 7.5, 0]} color="#ff9cc8" intensity={0} distance={70} decay={1.1} />
      <group ref={g}><Voxels items={trunk} /><Voxels items={leaves} mat={{ emissive: "#ff8fba" }} nightGlow={0.18} /></group>
      <instancedMesh ref={petals} args={[null, null, drops.length]} frustumCulled={false}><boxGeometry /><meshBasicMaterial color="#ffc2d8" /></instancedMesh>
    </group>
  );
}

const vert = `varying vec3 vW; varying vec3 vF; attribute vec3 aFlow;
void main(){
  mat4 im = mat4(1.);
#ifdef USE_INSTANCING
  im = instanceMatrix;
#endif
  vec4 w = modelMatrix * im * vec4(position, 1.);
  vW = w.xyz; vF = aFlow;
  gl_Position = projectionMatrix * viewMatrix * w;
}`;
const frag = `varying vec3 vW; varying vec3 vF; uniform float t; uniform vec2 flow; uniform float vert; uniform float night;
float h(vec2 p){ return fract(sin(dot(p, vec2(127.1, 311.7))) * 43758.5453); }
void main(){
  vec3 c;
  if (vert > .5) { // waterfall: columns of foam falling
    vec2 a = vec2(floor(vW.x*3.+vW.z*3.), floor(vW.y*3. + t*9.));
    float w = sin(a.x*1.7 + t*1.1) + sin(a.y*2.1 - t*1.4 + a.x);
    c = mix(vec3(.16,.6,.92), vec3(.5,.86,1.), step(1.05, w)*.7 + .1);
    c = mix(c, vec3(.92,.98,1.), step(.86, h(a)) * .75);
  } else { // rivers: soft ripple bands that travel with the current, plus drifting glints
    float mv = step(.01, length(vF.xy)), sp = mv > .5 ? 1. : (vF.z > .5 ? .12 : 1.); // rivers carry a flow vector, t2 lakes and ponds stand nearly still, t1 water uses the global current
    vec2 f = mv > .5 ? normalize(vF.xy) : normalize(flow), p = floor(vW.xz * 6.) / 6., tt = vec2(t * sp);
    float u = dot(p, f), v = dot(p, vec2(-f.y, f.x));
    float s1 = sin(u * 2.4 - tt.x * 4.2 + sin(v * 2.6 + tt.x * .6) * 1.3);
    float s2 = sin(u * 4.1 - tt.x * 6.5 + sin(v * 4.3 - tt.x * .9) * 1.1);
    float band = smoothstep(.45, .95, s1) * .55 + smoothstep(.7, .98, s2) * .35;
    c = mix(vec3(.14,.52,.86), vec3(.42,.8,1.), band);
    vec2 g = floor((vW.xz - f * tt.x * 2.6 * .95) * 4.);
    c = mix(c, vec3(.95,.99,1.), step(.93, h(g)) * .8);
  }
  c *= 1. - .62 * night;
  gl_FragColor = vec4(c, vert > .5 ? .9 : .88);
}`;
function useWaterUniforms(vertical) {
  const u = useMemo(() => ({ t: { value: 0 }, flow: { value: new THREE.Vector2(0.9, 0.45) }, vert: { value: vertical ? 1 : 0 }, night: { value: 0 } }), [vertical]);
  useFrame((s) => { u.t.value = useWorld.getState().reduced ? 0 : s.clock.elapsedTime; u.night.value = sky.night; });
  return u;
}
// Every pond block, one instanced animated sheet.
export function WaterTiles({ tiles }) {
  const ref = useRef(), u = useWaterUniforms(false);
  useLayoutEffect(() => {
    if (!ref.current) return;
    tiles.forEach((it, i) => { m4.makeTranslation(...it.p); ref.current.setMatrixAt(i, m4); });
    ref.current.instanceMatrix.needsUpdate = true;
  }, [tiles]);
  const flows = useMemo(() => { const a = new Float32Array(tiles.length * 3); tiles.forEach((it, i) => { if (it.f) { a[i * 3] = it.f[0]; a[i * 3 + 1] = it.f[1]; } a[i * 3 + 2] = it.still ? 1 : 0; }); return a; }, [tiles]);
  if (!tiles.length) return null;
  return (
    <instancedMesh key={tiles.length} ref={ref} args={[null, null, tiles.length]} frustumCulled={false}>
      <boxGeometry args={[1, 0.2, 1]}><instancedBufferAttribute attach="attributes-aFlow" args={[flows, 3]} /></boxGeometry>
      <shaderMaterial vertexShader={vert} fragmentShader={frag} uniforms={u} transparent side={THREE.DoubleSide} />
    </instancedMesh>
  );
}
export function Fall({ at, axis, len = 10, w = 0.96, speed = 1 }) {
  const u = useWaterUniforms(true);
  useFrame((s) => { if (!useWorld.getState().reduced) u.t.value = s.clock.elapsedTime * speed; });
  return (
    <mesh position={[at[0], at[1] - len / 2, at[2]]} rotation-y={axis === "x" ? Math.PI / 2 : 0}>
      <planeGeometry args={[w, len]} />
      <shaderMaterial vertexShader={vert} fragmentShader={frag} uniforms={u} transparent side={THREE.DoubleSide} />
    </mesh>
  );
}

// Rising puffs (spray at the waterfall lip).
export function Puffs({ at, count = 8, rise = 1.6, color = "#ffffff", size = 0.35, spread = 0.2, speed = 0.35 }) {
  const ref = useRef();
  const puffs = useMemo(() => Array.from({ length: count }, (_, i) => ({ o: i / count, dx: Math.sin(i * 7.3) * spread, dz: Math.cos(i * 3.1) * spread })), [count, spread]);
  useFrame((s) => {
    const reduced = useWorld.getState().reduced, t = s.clock.elapsedTime;
    puffs.forEach((p, i) => {
      const k = reduced ? p.o : (p.o + t * speed) % 1, sz = size * (1 - k * 0.6);
      m4.compose(v3.set(at[0] + p.dx * (1 + k), at[1] + k * rise, at[2] + p.dz * (1 + k)), q0, new THREE.Vector3(sz, sz, sz));
      ref.current.setMatrixAt(i, m4);
    });
    ref.current.instanceMatrix.needsUpdate = true;
  });
  return <instancedMesh ref={ref} args={[null, null, count]} frustumCulled={false}><boxGeometry /><meshBasicMaterial color={color} transparent opacity={0.55} /></instancedMesh>;
}

// Fireflies drifting over the meadow and trees: they fade in with the night and blink on their own rhythm.
export function Fireflies({ spots, count = 90 }) {
  const ref = useRef(), mref = useRef();
  const flies = useMemo(() => {
    const r = rng(21);
    return Array.from({ length: Math.min(count, spots.length ? count : 0) }, () => { const s = spots[Math.floor(r() * spots.length)]; return { x: s[0] + (r() - 0.5), z: s[1] + (r() - 0.5), y: s[2] + 0.4 + r() * 1.8, o: r() * 20, sp: 0.3 + r() * 0.5, a: 0.3 + r() * 0.6 }; });
  }, [spots, count]);
  useFrame((st) => {
    if (!ref.current) return;
    const t = useWorld.getState().reduced ? 0 : st.clock.elapsedTime, n = sky.night;
    mref.current.opacity = n * 0.95;
    ref.current.visible = n > 0.02;
    flies.forEach((f, i) => {
      const k = Math.max(0, Math.sin(t * f.sp * 2 + f.o)) ** 2 * n;
      m4.compose(v3.set(f.x + Math.sin(t * f.sp + f.o) * f.a, f.y + Math.sin(t * f.sp * 1.7 + f.o) * 0.3, f.z + Math.cos(t * f.sp * 0.8 + f.o) * f.a), q0, new THREE.Vector3(0.09 + k * 0.07, 0.09 + k * 0.07, 0.09 + k * 0.07));
      ref.current.setMatrixAt(i, m4);
    });
    ref.current.instanceMatrix.needsUpdate = true;
  });
  if (!flies.length) return null;
  return <instancedMesh ref={ref} args={[null, null, flies.length]} frustumCulled={false}><boxGeometry /><meshBasicMaterial ref={mref} color="#dfff6a" transparent opacity={0} depthWrite={false} blending={THREE.AdditiveBlending} /></instancedMesh>;
}
