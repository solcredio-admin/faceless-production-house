import { hash, key, mountainZone, behindTree } from "../../lib/town.mjs";

// The classic town's block map (lib/town.mjs) turned into 3D voxel lists. Pure data: no three.js here.
export const LV = 0.75, WALLH = 1.25;
export const topY = (z) => 2 + LV * z;
const CALM = ["#6fae58", "#66a652", "#76b65e", "#5f9e4e"];
const GRASS = ["#58c73f", "#4cbb3a", "#63cf45", "#3fae38"], MEADOW = ["#6ad04a", "#5cc43f"], DIRT = ["#6b3a2b", "#5a2f26"];
const QUARTERS = { hue: 255 };
const PROP = { // classic furniture name -> prop library name
  shelf: "shelf", globe: "globe", books: "paints", lamp: "lamp", plant: "plant", cabinet: "cabinet", board: "easel", magnifier: "globe",
  easel: "easel", paints: "paints", papers: "table", typewriter: "desk", coffee: "crate", camera: "camera", reel: "reel", spotlight: "lamp",
  speaker: "speaker", mic: "mic", mixer: "table", server: "rack", flask: "flask", barrel: "crate", cinema: "screen", projector: "camera",
  seat: "seat", popcorn: "crate", dish: "mailbox", mailbox: "mailbox", parcel: "crate", clapper: "clapper", telescope: "camera", beacon: "lamp",
};
// Furniture by task (first matching token wins, same order as the classic themes), cycled to fill the room.
const TASK = [
  ["research", ["shelf", "shelf", "globe", "desk", "lamp", "plant", "cabinet", "table", "shelf", "crate", "paints", "lamp"], "board"],
  ["topic", ["cabinet", "flask", "desk", "globe", "cabinet", "lamp", "table", "plant", "shelf", "flask", "crate"], "board"],
  ["ingest", ["camera", "tablet", "reel", "desk", "multimon", "lamp", "crate", "cabinet", "plant", "table", "camera", "reel"], "monitors"],
  ["curated", ["camera", "tablet", "easel", "desk", "reel", "lamp", "table", "plant", "crate", "cabinet", "tablet", "easel"], "frames"],
  ["style_reference", ["easel", "paints", "tablet", "lamp", "desk", "plant", "easel", "paints", "table", "cabinet", "crate"], "frames"],
  ["storyboard", ["tablet", "easel", "tablet", "paints", "tablet", "easel", "lamp", "tablet", "table", "tablet", "easel", "plant", "tablet", "paints", "tablet", "easel"], "frames"],
  ["script", ["desk", "desk", "desk", "desk", "lamp", "desk", "desk", "shelf", "desk", "desk", "plant", "desk", "desk", "lamp", "desk", "shelf"], "board"],
  ["assets", ["multimon", "camera", "multimon", "reel", "multimon", "crate", "multimon", "camera", "lamp", "multimon", "reel", "multimon", "crate", "multimon", "cabinet", "multimon"], "monitors"],
  ["animate", ["easel", "desk", "paints", "easel", "lamp", "table", "plant", "desk", "reel", "paints", "crate"], "frames"],
  ["tts", ["mic", "speaker", "mic", "table", "speaker", "lamp", "desk", "speaker", "plant", "mic", "crate"], "board"],
  ["render", ["rack", "rack", "desk", "reel", "crate", "rack", "table", "cabinet", "lamp", "desk", "rack", "reel"], "monitors"],
  ["video_qa", ["flask", "desk", "cabinet", "flask", "table", "lamp", "plant", "flask", "cabinet", "crate", "desk", "shelf"], "board"],
  ["archive", ["cabinet", "cabinet", "cabinet", "cabinet", "cabinet", "cabinet", "cabinet", "cabinet", "cabinet", "cabinet", "cabinet", "lamp"], "cabinet"],
  ["playback", ["seat", "seat", "seat", "seat", "seat", "seat", "seat", "speaker", "seat", "seat", "seat", "seat", "speaker", "seat", "seat", "lamp"], "screen"],
  ["publish", ["mailbox", "crate", "crate", "desk", "mailbox", "lamp", "table", "plant", "crate", "cabinet", "mailbox", "desk"], "board"],
  ["start", ["clapper", "camera", "desk", "seat", "lamp", "clapper", "table", "plant", "desk", "cabinet", "camera", "crate"], "board"],
  ["analytics", ["desk", "globe", "rack", "desk", "lamp", "table", "plant", "cabinet", "desk", "globe", "rack", "crate"], "monitors"],
  ["watchdog", ["rack", "rack", "beacon", "desk", "cabinet", "rack", "lamp", "table", "beacon", "crate", "rack", "plant"], "monitors"],
];
const FALLBACK = [["", ["crate", "plant", "lamp", "crate", "table", "cabinet", "crate", "plant", "lamp", "crate"], "board"]];
const taskKit = (kind = "") => (TASK.find(([tok]) => kind.includes(tok)) || FALLBACK[0]).slice(1);
const xy = (k) => k.split(",").map(Number);

export function makeFrame(town) {
  let minx = Infinity, maxx = -Infinity, miny = Infinity, maxy = -Infinity;
  for (const k of [...town.cells.keys(), ...town.scenery.keys()]) { const [x, y] = xy(k); minx = Math.min(minx, x); maxx = Math.max(maxx, x); miny = Math.min(miny, y); maxy = Math.max(maxy, y); }
  const cx = (minx + maxx + 1) / 2, cz = (miny + maxy + 1) / 2;
  return { minx, maxx, miny, maxy, cx, cz, R: Math.max(maxx - minx, maxy - miny) / 1.2 + 4, ext: Math.max(maxx - minx, maxy - miny) + 2 };
}
export const wx = (f, x) => x + 0.5 - f.cx;
export const wz = (f, y) => y + 0.5 - f.cz;

const floorColor = (surface, hue, n, x, y) => {
  const alt = (x + y) % 2;
  if (surface === "plank") return `hsl(${hue}, 38%, ${n % 2 ? 36 : 32}%)`;
  if (surface === "checker") return `hsl(${hue}, 30%, ${alt ? 46 : 36}%)`;
  if (surface === "metal") return `hsl(${hue}, 14%, ${n % 2 ? 52 : 47}%)`;
  return `hsl(${hue}, 26%, ${n % 2 ? 46 : 42}%)`; // stone
};

// owners[i] = { hue, color, floor, props } for room i; the sleeping hall uses a purple of its own.
export function groundData(town, f, owners) {
  const out = { pool: [], lit: [], sway: [], vines: [], dirt: [], floors: [], walls: [], grass: [], solid: [], glow: [], water: [], props: [], beds: [], rooms: new Map(), hero: null, falls: [], peaks: [] };
  let far = 1;
  for (const k of [...town.cells.keys(), ...town.scenery.keys()]) { const [a, b] = xy(k); far = Math.max(far, Math.abs(wx(f, a)) + Math.abs(wz(f, b))); }
  const solid = (a, b) => town.cells.has(key(a, b)) || town.scenery.has(key(a, b));
  const ROCK = ["#5b5560", "#4d4852", "#665f6b", "#544d5a"], VINE = ["#2f8f3a", "#3aa04a", "#26772f"], LEAF = ["#58c73f", "#7ad957", "#4cbb3a"];
  // The rock under each block: tapers towards the middle, ragged edges, a strata band, stalactites, and vines down the open sides.
  const column = (x, z, top, c, gx, gy) => {
    const n = hash(gx * 3 + 1, gy * 7 + 2), taper = 1 - (Math.abs(x) + Math.abs(z)) / far;
    const depth = Math.min(11, 1.5 + taper * 7.5 + (n % 100) / 40), t = top - 0.2, mid = -depth * 0.45;
    out.dirt.push({ p: [x, (t + mid) / 2, z], s: [1, t - mid, 1], c });
    out.dirt.push({ p: [x, t - (t - mid) * 0.62, z], s: [1.02, 0.1, 1.02], c: "#7a4a32" }); // strata band
    const w = 0.84 + ((n >>> 5) % 4) * 0.05;
    out.dirt.push({ p: [x, (mid - depth) / 2, z], s: [w, depth + mid, w], c: ROCK[n % 4] });
    if (n % 5 === 0) out.dirt.push({ p: [x, -depth - 0.7 - (n % 3) * 0.4, z], s: [0.34, 1.4 + (n % 3) * 0.8, 0.34], c: ROCK[(n >>> 2) % 4] }); // stalactite
    for (const [a, b] of [[1, 0], [0, 1], [-1, 0], [0, -1]]) {
      if (solid(gx + a, gy + b)) continue;
      const m = hash(gx * 11 + a * 5, gy * 13 + b * 3);
      if (m % 3 === 0) continue;
      for (const e of m % 2 ? [-0.25] : [-0.3, 0.2]) {
        const len = 0.8 + (m % 40) / 14, vx = x + a * 0.53 + (a ? 0 : e), vz = z + b * 0.53 + (b ? 0 : e);
        out.vines.push({ p: [vx, t - len / 2, vz], s: [0.07, len, 0.07], c: VINE[m % 3] });
        for (let y = 0.3; y < len; y += 0.55) out.vines.push({ p: [vx + a * 0.06 + (a ? 0 : 0.07), t - y, vz + b * 0.06 + (b ? 0 : 0.07)], s: [0.2, 0.14, 0.2], c: LEAF[(m + Math.floor(y * 2)) % 3] });
      }
    }
  };

  // Every trail gets its own character: planks, stone paving, stepping stones, and now and then a rope or arch bridge
  // over its middle. Most trails have no bridge at all.
  const STYLES = ["plank", "plank", "stone", "stone", "steps", "rope", "arch", "plank", "stone", "rope"], trailInfo = new Map(), seen = new Set();
  for (const [k0, c0] of town.cells) {
    if (c0.room !== null || seen.has(k0)) continue;
    const comp = [], q = [k0];
    seen.add(k0);
    while (q.length) { // flood-fill one trail
      const cur = q.shift(), [a, b] = xy(cur);
      comp.push(cur);
      for (const [dx, dy] of [[1, 0], [0, 1], [-1, 0], [0, -1]]) { const nk = key(a + dx, b + dy), nc = town.cells.get(nk); if (nc && nc.room === null && !seen.has(nk)) { seen.add(nk); q.push(nk); } }
    }
    const start = comp.reduce((m, k) => (xy(k)[0] + xy(k)[1] < xy(m)[0] + xy(m)[1] ? k : m)), order = [start], at = new Set([start]);
    for (let i = 0; i < order.length; i++) { const [a, b] = xy(order[i]); for (const [dx, dy] of [[1, 0], [0, 1], [-1, 0], [0, -1]]) { const nk = key(a + dx, b + dy); if (comp.includes(nk) && !at.has(nk)) { at.add(nk); order.push(nk); } } }
    const [sx, sy] = xy(start), style = STYLES[hash(sx * 5 + 3, sy * 9 + 1) % STYLES.length];
    order.forEach((k, idx) => trailInfo.set(k, { style, idx, len: order.length, bridge: (style === "rope" || style === "arch") && order.length >= 7 && idx >= 2 && idx <= order.length - 3 }));
  }
  const ground = topY(-1);
  const bridge = (ti, X, Z, h, open, n) => {
    if (ti.style === "rope") {
      for (let i = 0; i < 3; i++) out.floors.push({ p: [X, h - 0.06, Z - 0.34 + i * 0.34], s: [1, 0.07, 0.3], c: ["#a96b3a", "#b97a45", "#9a5f33"][(n + i) % 3] });
      for (const [a, b] of open) {
        const sag = 0.08 * Math.sin((ti.idx / ti.len) * Math.PI);
        out.solid.push({ p: [X + a * 0.48, h + 0.55 - sag, Z + b * 0.48], s: [a ? 0.04 : 1, 0.04, b ? 0.04 : 1], c: "#d9c7a0" }, { p: [X + a * 0.48, h + 0.25 - sag, Z + b * 0.48], s: [a ? 0.03 : 1, 0.03, b ? 0.03 : 1], c: "#d9c7a0" });
        if (ti.idx % 2 === 0) for (const e of [-0.48, 0.48]) out.solid.push({ p: [X + a * 0.48 + (a ? 0 : e), h + 0.3, Z + b * 0.48 + (b ? 0 : e)], s: [0.08, 0.6, 0.08], c: "#6e4222" });
      }
    } else { // arch: solid deck, side walls and stone pillars down to the ground
      out.floors.push({ p: [X, h - 0.12, Z], s: [1, 0.24, 1], c: n % 2 ? "#8a552c" : "#7e4c27" });
      out.solid.push({ p: [X, h - 0.34 - Math.sin((ti.idx / ti.len) * Math.PI) * 0.15, Z], s: [0.8, 0.2, 0.8], c: "#6e4222" });
      for (const [a, b] of open) out.solid.push({ p: [X + a * 0.44, h + 0.2, Z + b * 0.44], s: [a ? 0.12 : 1, 0.4, b ? 0.12 : 1], c: "#6e4222" }, { p: [X + a * 0.44, h + 0.42, Z + b * 0.44], s: [a ? 0.16 : 1, 0.06, b ? 0.16 : 1], c: "#b5ad9c" });
      if (ti.idx % 3 === 0) for (const [px, pz] of [[-0.3, -0.3], [0.3, 0.3]]) out.solid.push({ p: [X + px, (h - 0.24 + ground) / 2, Z + pz], s: [0.3, h - 0.24 - ground, 0.3], c: "#9a948a" });
    }
  };

  for (const [k, cell] of town.cells) {
    const [x, y] = xy(k), h = topY(cell.z), X = wx(f, x), Z = wz(f, y), n = hash(x, y);
    const room = cell.room === "quarters" ? town.quarters : cell.room === "grove" ? town.grove : cell.room === null ? null : town.rooms[cell.room];
    const owner = cell.room === "quarters" ? QUARTERS : cell.room === "grove" || cell.room === null ? null : owners[cell.room];
    const cave = room?.cave;
    const ti = cell.room === null ? trailInfo.get(k) : null;
    if (ti?.bridge) { bridge(ti, X, Z, h, [[1, 0], [0, 1], [-1, 0], [0, -1]].filter(([a, b]) => !town.cells.has(key(x + a, y + b)) || town.cells.get(key(x + a, y + b)).room !== null), n); continue; }
    column(X, Z, h, DIRT[n % 2], x, y);
    const color = cave ? GRASS[n % 4] : cell.room === null ? (ti?.style === "stone" ? (n % 2 ? "#bdb7ab" : "#aaa498") : ti?.style === "steps" ? GRASS[n % 4] : n % 2 ? "#b97a45" : "#a96b3a") : floorColor(owner?.floor || "stone", owner?.hue ?? 35, n, x, y);
    (cave ? out.grass : out.floors).push({ p: [X, h - 0.1, Z], s: [1, 0.2, 1], c: color });
    if (room && !cave) { // back walls only, open where a trail arrives
      const hue = owner?.hue ?? 35, wall = `hsl(${hue}, 30%, 62%)`, cap = `hsl(${hue}, 40%, 36%)`;
      if (!town.cells.has(key(x - 1, y))) out.walls.push({ p: [X - 0.43, h + WALLH / 2, Z], s: [0.14, WALLH, 1], c: wall }, { p: [X - 0.4, h + WALLH + 0.04, Z], s: [0.22, 0.08, 1.02], c: cap });
      if (!town.cells.has(key(x, y - 1))) out.walls.push({ p: [X, h + WALLH / 2, Z - 0.43], s: [1, WALLH, 0.14], c: wall }, { p: [X, h + WALLH + 0.04, Z - 0.4], s: [1.02, 0.08, 0.22], c: cap });
    }
    if (cell.bed != null) out.beds.push({ i: cell.bed, p: [X, h, Z] });
    if (cell.prop) {
      const kit = taskKit(owner?.kind)[0], t = cell.prop === "desk" ? "desk" : cell.prop === "crystal" || cell.prop === "rock" ? cell.prop : kit[Number(cell.prop.slice(1)) % kit.length];
      out.props.push({ t, room: cell.room, p: [X - 0.5, h, Z - 0.5], hue: owner?.hue ?? 35, color: owner?.color });
    }
    if (cell.room === null && ti?.style !== "steps") { // trail details: low rails on open sides, lanterns, flower pots
      const open = [[1, 0], [0, 1], [-1, 0], [0, -1]].filter(([a, b]) => !town.cells.has(key(x + a, y + b)));
      for (const [a, b] of open) {
        out.solid.push({ p: [X + a * 0.46, h + 0.3, Z + b * 0.46], s: [a ? 0.06 : 1, 0.06, b ? 0.06 : 1], c: ti?.style === "stone" ? "#8d877b" : "#8a552c" });
        for (const e of [-0.45, 0.45]) out.solid.push({ p: [X + a * 0.46 + (a ? 0 : e), h + 0.2, Z + b * 0.46 + (b ? 0 : e)], s: [0.09, 0.4, 0.09], c: ti?.style === "stone" ? "#7d786d" : "#6e4222" });
      }
      if ((ti ? ti.idx % 3 === 1 : n % 4 === 0) && open.length) { // street lamp: iron post, cap, glowing lantern, and a warm pool on the path at night
        const [a, b] = open[0], lx = X + a * 0.42, lz = Z + b * 0.42;
        out.solid.push({ p: [lx, h + 0.7, lz], s: [0.08, 1.4, 0.08], c: "#2f3340" }, { p: [lx, h + 0.06, lz], s: [0.22, 0.12, 0.22], c: "#3a3f4f" }, { p: [lx, h + 1.62, lz], s: [0.34, 0.06, 0.34], c: "#2f3340" });
        out.glow.push({ p: [lx, h + 1.45, lz], s: [0.26, 0.28, 0.26], c: "#ffe9a0" });
        out.pool.push({ p: [X, h + 0.12, Z], s: [1.1, 0.02, 1.1], c: "#000000" });
      }
      if (n % 7 === 1) { out.solid.push({ p: [X - 0.3, h + 0.12, Z + 0.3], s: [0.22, 0.24, 0.22], c: "#a0522d" }, { p: [X - 0.3, h + 0.32, Z + 0.3], s: [0.3, 0.2, 0.3], c: n % 2 ? "#ff9bd2" : "#ffe94a" }); }
      if (n % 11 === 2) out.solid.push({ p: [X + 0.25, h + 0.12, Z - 0.25], s: [0.35, 0.24, 0.35], c: "#9a948a" }, { p: [X + 0.25, h + 0.3, Z - 0.25], s: [0.28, 0.1, 0.28], c: "#b5ad9c" }); // stone marker
    }
    if (room && !cave && cell.room !== "quarters") { // rug round the work spot
      if (Math.abs(x - room.spot[0]) <= 1 && Math.abs(y - room.spot[1]) <= 1 && !cell.blocked) out.floors.push({ p: [X, h + 0.02, Z], s: [0.92, 0.04, 0.92], c: `hsl(${owner?.hue ?? 35}, 55%, ${(x + y) % 2 ? 44 : 38}%)` });
      else if (!cell.blocked && !cell.prop && n % 8 === 0) out.solid.push({ p: [X + 0.15, h + 0.03, Z - 0.1], s: [0.3, 0.05, 0.38], c: "#f4efe6" }, { p: [X + 0.2, h + 0.06, Z - 0.05], s: [0.24, 0.03, 0.3], c: "#e8dcc0" }); // loose papers
    }
    if (ti?.style === "steps") { out.solid.push({ p: [X + ((n % 3) - 1) * 0.12, h + 0.04, Z - 0.2], s: [0.5, 0.08, 0.4], c: "#a8a296" }, { p: [X - ((n % 3) - 1) * 0.1, h + 0.04, Z + 0.25], s: [0.4, 0.08, 0.36], c: "#bdb7ab" }); if (n % 3 === 0) out.solid.push({ p: [X + 0.35, h + 0.15, Z + 0.35], s: [0.14, 0.3, 0.14], c: ["#ffe94a", "#ff9bd2", "#9bd2ff"][n % 3] }); }
    else if (ti?.style === "plank" && n % 3 === 0) out.floors.push({ p: [X, h + 0.02, Z], s: [0.5, 0.04, 0.96], c: "#d29a5c" }); // plank joint
    else if (ti?.style === "stone" && n % 2 === 0) out.floors.push({ p: [X, h + 0.02, Z], s: [0.92, 0.03, 0.04], c: "#8d877b" }); // paving seam
    if (room && !cave) {
      const hue = owner?.hue ?? 35, backX = !town.cells.has(key(x - 1, y)), backY = !town.cells.has(key(x, y - 1));
      const door = Math.abs(x * 3 + y * 5) % 7 === 0, poster = Math.abs(x * 5 + y * 3) % 4 === 0, win = n % 5 === 0;
      const dec = (axis) => { // door, window or poster on a back wall
        const to = (list) => axis === "x" ? (dx, dy, dz, sx, sy, sz, c) => list.push({ p: [X - 0.35 + dx, h + dy, Z + dz], s: [sx, sy, sz], c }) : (dx, dy, dz, sx, sy, sz, c) => list.push({ p: [X + dz, h + dy, Z - 0.35 + dx], s: [sz, sy, sx], c });
        const at = to(out.solid), atl = to(out.lit), atg = to(out.glow); // lit: window panes that glow warm at night; glow: wall lamps
        if (door) { at(0, 0.45, 0, 0.05, 0.9, 0.5, "#4a2f1f"); at(0.01, 0.95, 0, 0.06, 0.08, 0.62, "#d9a441"); at(0.02, 0.3, 0.18, 0.05, 0.08, 0.06, "#f2c14e"); }
        else if (win) { at(0, 0.7, 0, 0.05, 0.5, 0.55, "#fffdf6"); atl(0.01, 0.7, 0, 0.06, 0.42, 0.47, "#8fd3ff"); at(0.02, 0.7, 0, 0.07, 0.04, 0.47, "#fffdf6"); }
        else if (n % 7 === 3 && !poster) atg(0.02, 0.95, 0, 0.1, 0.16, 0.16, "#ffd84a"); // wall lamp
        else if (poster) { at(0, 0.7, 0, 0.04, 0.5, 0.5, owner?.color || "#8b7bd8"); at(0.01, 0.82, 0.05, 0.05, 0.12, 0.3, "#ffffff"); }
      };
      const art = taskKit(owner?.kind)[1];
      if (backY && art && !door && !win && Math.abs(x * 7 + y) % 3 === 0 && (art !== "screen" || Math.abs(x + y) % 2 === 0)) out.props.push({ t: art, room: cell.room, p: [X - 0.5, h, Z - 0.5], wall: true, hue, color: owner?.color });
      if (backX) dec("x");
      if (backY) dec("z");
      if (backX && backY) out.walls.push({ p: [X - 0.4, h + WALLH / 2 + 0.1, Z - 0.4], s: [0.26, WALLH + 0.2, 0.26], c: `hsl(${hue}, 35%, 30%)` }); // corner post
    }
    const r = out.rooms.get(cell.room) || out.rooms.set(cell.room, []).get(cell.room);
    if (cell.room !== null && cell.room !== "grove" && !cell.blocked) out.pool.push({ p: [X, h + 0.11, Z], s: [1, 0.02, 1], c: "#000000" }); // warm light on the floor at night
    if (cell.room !== null && cell.room !== "grove") r.push({ x: X, z: Z, h, wall: room && !cave });
  }

  // t2 sleeping quarters with personality: a star rug, a fireplace and shelves on the back wall, fairy lights, a lamp and nightstand by every bed, plants in the corners
  if (town.t2) {
    const q = town.quarters, inHall = (a, b) => town.cells.get(key(a, b))?.room === "quarters", hh = topY(q.z), cx = q.spot[0], cy = q.spot[1];
    const STAR = ["#ffd84a", "#ff9bd2", "#9bd2ff", "#b388ff"];
    const top = (a) => [...town.cells].filter(([k, c]) => c.room === "quarters" && xy(k)[0] === a).map(([k]) => xy(k)[1]).sort((m, n2) => m - n2)[0];
    for (const [k, c] of town.cells) {
      if (c.room !== "quarters") continue;
      const [x, y] = xy(k), X = wx(f, x), Z = wz(f, y), n = hash(x, y), d = Math.max(Math.abs(x - cx), Math.abs(y - cy));
      if (d <= 2 && (Math.abs(x - cx) + Math.abs(y - cy)) % 2 === 0) out.floors.push({ p: [X, hh + 0.07, Z], s: [0.96, 0.03, 0.96], c: d === 0 ? "#ffd84a" : d === 1 ? "#7b4bd0" : "#4b2a8a" }); // star rug
      if (!inHall(x - 1, y)) out.glow.push({ p: [X - 0.42, hh + 1.12, Z], s: [0.1, 0.1, 0.1], c: STAR[n % 4] }); // fairy lights along the back walls
      if (!inHall(x, y - 1)) out.glow.push({ p: [X, hh + 1.12, Z - 0.42], s: [0.1, 0.1, 0.1], c: STAR[(n >>> 3) % 4] });
      if (c.bed != null && inHall(x + 1, y)) { // nightstand and a warm lamp
        out.solid.push({ p: [X + 1, hh + 0.2, Z], s: [0.5, 0.4, 0.5], c: "#7a4a2a" }, { p: [X + 1, hh + 0.45, Z], s: [0.1, 0.16, 0.1], c: "#3a3f4f" });
        out.glow.push({ p: [X + 1, hh + 0.62, Z], s: [0.22, 0.2, 0.22], c: "#ffe9a0" });
      }
    }
    const back = top(cx), bx = wx(f, cx), bz = wz(f, back);
    if (back !== undefined) { // fireplace in the middle of the back wall, shelves either side
      out.solid.push({ p: [bx, hh + 0.55, bz - 0.2], s: [1.8, 1.1, 0.5], c: "#8d877b" }, { p: [bx, hh + 1.15, bz - 0.2], s: [2.0, 0.1, 0.6], c: "#6e4222" }, { p: [bx, hh + 0.4, bz + 0.07], s: [0.9, 0.6, 0.06], c: "#1b1b22" });
      out.glow.push({ p: [bx - 0.15, hh + 0.3, bz + 0.1], s: [0.3, 0.3, 0.06], c: "#ff9a3a" }, { p: [bx + 0.2, hh + 0.25, bz + 0.1], s: [0.26, 0.2, 0.06], c: "#ffd84a" });
      for (const s of [-3, 3]) if (inHall(cx + s, back)) out.props.push({ t: "shelf", room: "quarters", p: [wx(f, cx + s) - 0.5, hh, wz(f, back) - 0.5], hue: 255 });
    }
    for (const [a, b] of [[q.x, q.y], [q.x + q.w - 1, q.y], [q.x, q.y + q.d - 1], [q.x + q.w - 1, q.y + q.d - 1]]) { // plants and lamps in the corners
      const kc = [...town.cells].find(([k2, c2]) => c2.room === "quarters" && Math.abs(xy(k2)[0] - a) + Math.abs(xy(k2)[1] - b) <= 3 && !c2.bed && !c2.blocked);
      if (kc) { const [ka, kb] = xy(kc[0]); out.props.push({ t: (ka + kb) % 2 ? "plant" : "lamp", room: "quarters", p: [wx(f, ka) - 0.5, hh, wz(f, kb) - 0.5], hue: 255 }); }
    }
  }

  // t2 room detail: a curb in each room's colour along its open edges, trim and posts on the back walls, a rug at the desk, plants and lamps in the corners
  if (town.t2) {
    const DIRS4 = [[1, 0], [0, 1], [-1, 0], [0, -1]];
    for (const [k, c] of town.cells) {
      if (c.room === null || c.room === "quarters" || c.room === "grove") continue;
      const room = town.rooms[c.room], own = owners[c.room];
      if (!room || !own) continue;
      const [x, y] = xy(k), X = wx(f, x), Z = wz(f, y), h = topY(c.z), n = hash(x, y), hue = own.hue ?? 0;
      const inRoom = (a, b) => town.cells.get(key(a, b))?.room === c.room, trail = (a, b) => town.cells.get(key(a, b))?.room === null;
      for (const [a, b] of DIRS4) if (!inRoom(x + a, y + b) && !trail(x + a, y + b)) out.solid.push({ p: [X + a * 0.46, h + 0.09, Z + b * 0.46], s: [a ? 0.09 : 1.02, 0.18, b ? 0.09 : 1.02], c: `hsl(${hue}, 85%, 64%)` }); // coloured curb, doorways left open
      for (const [a, b] of DIRS4) { // the room's look continues down its outer cliff: frieze, windows, banners, buttresses and lanterns
        if (inRoom(x + a, y + b) || trail(x + a, y + b) || town.cells.has(key(x + a, y + b))) continue;
        const fx = X + a * 0.53, fz = Z + b * 0.53, sx = (w) => (a ? 0.05 : w), sz = (w) => (b ? 0.05 : w), pa = b ? 1 : 0, pb = a ? 1 : 0; // pa/pb: step along the edge
        out.solid.push({ p: [fx, h - 0.2, fz], s: [sx(1.02), 0.12, sz(1.02)], c: `hsl(${hue}, 75%, 58%)` });
        if (n % 3 === 0 && !room.cave) {
          // layers from the wall outwards, none sharing a face: frame, glass, thin bars
          out.solid.push({ p: [fx, h - 0.75, fz], s: [sx(0.64), 0.6, sz(0.64)], c: `hsl(${hue}, 40%, 82%)` });
          out.lit.push({ p: [fx + a * 0.035, h - 0.75, fz + b * 0.035], s: [sx(0.5), 0.46, sz(0.5)], c: "#8fd3ff" });
          out.solid.push({ p: [fx + a * 0.055, h - 0.75, fz + b * 0.055], s: [sx(0.52), 0.04, sz(0.52)], c: `hsl(${hue}, 40%, 82%)` }, { p: [fx + a * 0.055, h - 0.75, fz + b * 0.055], s: [a ? 0.04 : 0.04, 0.5, b ? 0.04 : 0.04], c: `hsl(${hue}, 40%, 82%)` });
        } else if (n % 3 === 1) { // hanging banner
          out.solid.push({ p: [fx + a * 0.02 + pa * 0.25, h - 0.9, fz + b * 0.02 + pb * 0.25], s: [sx(0.26), 1.0, sz(0.26)], c: `hsl(${hue}, 80%, 52%)` }, { p: [fx + a * 0.03 + pa * 0.25, h - 1.45, fz + b * 0.03 + pb * 0.25], s: [sx(0.14), 0.12, sz(0.14)], c: "#ffd84a" });
        }
        if (n % 5 === 0) out.solid.push({ p: [X + a * 0.58 + pa * 0.4, (h + topY(-1)) / 2 - 0.1, Z + b * 0.58 + pb * 0.4], s: [a ? 0.2 : 0.22, h - topY(-1) + 0.2, b ? 0.2 : 0.22], c: `hsl(${hue}, 25%, 42%)` }); // buttress down to the meadow
        if (n % 4 === 2) { out.solid.push({ p: [fx + a * 0.08, h - 0.05, fz + b * 0.08], s: [0.06, 0.2, 0.06], c: "#3a3f4f" }); out.glow.push({ p: [fx + a * 0.08, h - 0.22, fz + b * 0.08], s: [0.18, 0.2, 0.18], c: "#ffe9a0" }); }
      }
      if (room.cave) continue;
      const bx = !inRoom(x - 1, y), bz = !inRoom(x, y - 1);
      if (bx || bz) {
        const nb = (a, b) => ({ p: [X + a, 0, Z + b] });
        if (bx) { out.solid.push({ p: [X - 0.33, h + 0.09, Z], s: [0.05, 0.18, 1], c: `hsl(${hue}, 40%, 82%)` }); if (n % 3 === 0) out.solid.push({ p: [X - 0.4, h + 0.7, Z - 0.46], s: [0.16, 1.4, 0.16], c: `hsl(${hue}, 45%, 38%)` }); }
        if (bz) { out.solid.push({ p: [X, h + 0.09, Z - 0.33], s: [1, 0.18, 0.05], c: `hsl(${hue}, 40%, 82%)` }); if (n % 3 === 0) out.solid.push({ p: [X - 0.46, h + 0.7, Z - 0.4], s: [0.16, 1.4, 0.16], c: `hsl(${hue}, 45%, 38%)` }); }
        void nb;
      }
      const [sx, sy] = room.spot, dd = Math.max(Math.abs(x - sx), Math.abs(y - sy));
      if (dd <= 1 && !c.blocked) out.floors.push({ p: [X, h + 0.07, Z], s: [0.96, 0.03, 0.96], c: dd === 1 ? `hsl(${hue}, 70%, 55%)` : `hsl(${hue}, 55%, 36%)` }); // rug at the work spot
      const outside = DIRS4.filter(([a, b]) => !inRoom(x + a, y + b)).length;
      if (outside >= 2 && !c.blocked && !c.prop && dd > 2) out.props.push({ t: n % 2 ? "plant" : "lamp", room: c.room, p: [X - 0.5, h, Z - 0.5], hue }); // corners
    }
  }

  // t2 gates: where a trail meets a room it passes under an arch in that room's colours, and the first paving blocks take its tint
  if (town.t2) for (const [k, c] of town.cells) {
    if (c.room !== null) continue;
    const [x, y] = xy(k), X = wx(f, x), Z = wz(f, y), h = topY(c.z);
    for (const [a, b] of [[1, 0], [0, 1], [-1, 0], [0, -1]]) {
      const nc = town.cells.get(key(x + a, y + b));
      if (!nc || nc.room === null) continue;
      const hue = nc.room === "quarters" ? 255 : nc.room === "grove" ? null : owners[nc.room]?.hue;
      if (hue == null) continue;
      out.floors.push({ p: [X, h + 0.07, Z], s: [0.9, 0.03, 0.9], c: `hsl(${hue}, 45%, 72%)` });
      const across = (w) => (a ? 0.14 : w), along = (w) => (b ? 0.14 : w), ex = (a ? 0 : 1), ez = (a ? 1 : 0); // posts stand either side of the path, lintel across it
      for (const s of [-0.42, 0.42]) out.solid.push({ p: [X + ex * s, h + 0.7, Z + ez * s], s: [0.14, 1.4, 0.14], c: `hsl(${hue}, 50%, 40%)` });
      out.solid.push({ p: [X, h + 1.45, Z], s: [a ? 0.2 : 1.1, 0.16, b ? 0.2 : 1.1], c: `hsl(${hue}, 80%, 60%)` });
      out.glow.push({ p: [X, h + 1.2, Z], s: [0.2, 0.22, 0.2], c: "#ffe9a0" });
      void across; void along;
    }
  }

  // t2 plinth: a paved, stepped apron round each room in its colour, with lanterns, so the rooms read apart from the terrain
  if (town.t2) {
    const seen = new Set();
    for (const [k, c] of town.cells) {
      if (c.room === null || c.room === "grove") continue;
      const own = owners[c.room]; if (!own) continue;
      const [x, y] = xy(k), h = topY(c.z), hue = own.hue ?? 0;
      for (let a = -1; a <= 1; a++) for (let b = -1; b <= 1; b++) {
        const nk = key(x + a, y + b); if ((!a && !b) || town.cells.has(nk) || seen.has(nk)) continue;
        seen.add(nk);
        const X = wx(f, x + a), Z = wz(f, y + b), n = hash(x + a, y + b), step = a && b;
        out.solid.push({ p: [X, h - 0.8, Z], s: [1.02, 1.0, 1.02], c: `hsl(${hue}, 18%, ${step ? 52 : 60}%)` }, { p: [X, h - 0.27, Z], s: [1.02, 0.1, 1.02], c: n % 4 ? `hsl(${hue}, 55%, 74%)` : `hsl(${hue}, 70%, 62%)` });
        if (n % 5 === 0 && !step) { out.solid.push({ p: [X, h + 0.35, Z], s: [0.1, 1.1, 0.1], c: "#2b2f3b" }); out.glow.push({ p: [X, h + 1.0, Z], s: [0.26, 0.26, 0.26], c: "#ffe9a0" }); }
      }
    }
  }

  // Ground one level below the town: meadow, ponds, trees and clutter.
  const base = topY(-1), onEdge = [];
  // t2 terrain: distance to the nearest water (shores slope up from the waterline) and to the nearest room or trail block (rises stay below its floor beside it)
  const dWater = new Map(), dTown = new Map();
  if (town.t2) {
    const spread = (seeds, out, init) => { const q = []; for (const [k, v] of seeds) { out.set(k, v); q.push(k); } for (let i = 0; i < q.length; i++) { const k = q[i], [a, b] = xy(k), cur = out.get(k); if (cur[0] >= 9) continue; for (const [dx, dy] of [[1, 0], [0, 1], [-1, 0], [0, -1]]) { const nk = key(a + dx, b + dy); if (town.scenery.has(nk) && !out.has(nk) && !(init && town.scenery.get(nk).water && out === dTown && false)) { out.set(nk, [cur[0] + 1, cur[1]]); q.push(nk); } } } };
    spread([...town.scenery].filter(([, s]) => s.water).map(([k]) => [k, [0, 0]]), dWater);
    spread([...town.cells].map(([k, c]) => [k, [0, c.z]]), dTown);
  }
  for (const [k, s] of town.scenery) {
    const [x, y] = xy(k), X = wx(f, x), Z = wz(f, y), n = hash(x, y);
    if (s.water) {
      column(X, Z, base - 0.4, DIRT[n % 2], x, y); // pond: earth, a blue bed, then the water block flush with the bank
      out.floors.push({ p: [X, base - 0.45, Z], s: [1, 0.3, 1], c: n % 2 ? "#2a6f8c" : "#245f7a" });
      out.water.push({ p: [X, base - 0.2, Z], s: [1, 1, 1], f: s.flow ? [s.flow[0], s.flow[1]] : null, still: s.kind === "lake" || s.kind === "pond" });
      if (s.lake && n % 3 === 0) { // lily pads, some with a flower
        const ox = ((n >>> 3) % 5 - 2) * 0.12, oz = ((n >>> 6) % 5 - 2) * 0.12;
        out.solid.push({ p: [X + ox, base + 0.33, Z + oz], s: [0.46, 0.04, 0.46], c: n % 2 ? "#3fae4a" : "#2f9a3e" });
        if (n % 6 === 0) out.solid.push({ p: [X + ox, base + 0.4, Z + oz], s: [0.16, 0.12, 0.16], c: ["#ff9bd2", "#ffffff", "#ffd1e6"][(n >>> 9) % 3] });
        else if (n % 9 === 0) out.solid.push({ p: [X - 0.28, base + 0.33, Z + 0.25], s: [0.3, 0.04, 0.3], c: "#4dc058" });
      }
      if ([[1, 0], [0, 1], [-1, 0], [0, -1]].some(([a, b]) => !town.scenery.has(key(x + a, y + b)) && !town.cells.has(key(x + a, y + b)))) onEdge.push({ x: X, z: Z, dx: [[1, 0], [0, 1], [-1, 0], [0, -1]].find(([a, b]) => !town.scenery.has(key(x + a, y + b)) && !town.cells.has(key(x + a, y + b))) });
      continue;
    }
    // Rolling meadow: two layers of smooth noise lift the ground in quarter-block steps (never above the room floors), so it terraces into mounds and hollows.
    let lift = 0.25 * Math.round(2 * (0.65 * vnoise(x / 3.2, y / 3.2) + 0.35 * vnoise(x / 1.4 + 9, y / 1.4 + 4)));
    if (town.t2) { // hills up to ~3 blocks, kept lower than any room floor beside them and valleys round the water
      const dw = dWater.get(k)?.[0] ?? 9, [dt, zt] = dTown.get(k) ?? [9, 0];
      const h0 = 3 * (0.6 * vnoise(x / 5, y / 5) + 0.4 * vnoise(x / 2.2 + 9, y / 2.2 + 4)), capW = 0.35 + 0.55 * (dw - 1), capR = topY(zt) - base - 1.1 + 0.55 * (dt - 1); // ground sits below the room floors, so every room stands on a raised plinth // hills climb right up to a room's edge
      lift = Math.max(0.35, 0.25 * Math.round(Math.min(h0, capW, capR) / 0.25));
    }
    const gt = base + lift;
    column(X, Z, gt, DIRT[n % 2], x, y);
    out.grass.push({ p: [X, gt - 0.1, Z], s: [1.02, 0.2, 1.02], c: town.t2 ? (n % 4 ? CALM[n % 4] : CALM[(n >>> 4) % 4]) : n % 4 ? GRASS[n % 4] : MEADOW[n % 2] }); // t2 meadow is calmer, so the rooms stand out
    if (lift >= 0.5 && n % 14 === 0) out.solid.push({ p: [X + 0.2, gt + 0.15, Z - 0.1], s: [0.5, 0.3, 0.45], c: "#8a8d90" }, { p: [X - 0.15, gt + 0.1, Z + 0.2], s: [0.3, 0.2, 0.3], c: "#6f7377" }); // outcrop on the high ground
    if (s.asset) asset(out, s.asset, X, gt, Z, n);
  }
  // the big cherry tree: a free meadow block near the back of the sleeping hall
  const q = town.quarters, spots = [...town.scenery].filter(([, s]) => !s.water).map(([k]) => xy(k))
    .sort((a, b) => a[0] + a[1] + (Math.hypot(a[0] - q.x, a[1] - q.y) > 8 ? 100 : 0) - (b[0] + b[1] + (Math.hypot(b[0] - q.x, b[1] - q.y) > 8 ? 100 : 0)));
  if (town.t2 && town.grove) { // snow-capped mountains side by side behind the tree; the tree's lake is their boundary
    const base = topY(-1), g = town.grove.spot, n = 26, peaks = [], H = new Map();
    for (let m = 0; m < n; m++) {
      const row = m % 3 === 2 ? 2 : m % 2, i = m >> 1, u = ((m % 9) - 4) / 4 + (row ? 0.12 : 0), r = row === 2 ? 6 + (hash(m, 3) % 4) : 9 + (hash(m, 3) % 7) + row * 3, k = row === 2 ? 11 + (hash(m, 5) % 6) : row ? 32 + (hash(m, 5) % 12) : 15 + (hash(m, 5) % 10); void i;
      peaks.push({ x: g[0] - k * 0.7 + u * 44, y: g[1] - k * 0.7 - u * 44, r, h: (row === 2 ? 9 + (hash(m, 9) % 9) : 18 + (hash(m, 9) % 18) + row * 6) * (1 - Math.abs(u) * 0.2) });
    }
    for (let i = 0; i < 7; i++) peaks.push({ x: g[0] - 15 - (hash(i, 21) % 9), y: g[1] + 6 + i * 11, r: 8 + (hash(i, 22) % 4), h: 13 + (hash(i, 23) % 14) }); // down the island's left flank
    for (let x = g[0] - 78; x <= g[0] + 30; x++) for (let y = g[1] - 78; y <= g[1] + 90; y++) {
      const dl = mountainZone(town.cells, town.grove, x, y); if (dl === null) continue;
      let top = 0; for (const pk of peaks) { const d = Math.hypot(x - pk.x, y - pk.y) + (hash(x, y) % 100) / 100 * 1.4; if (d < pk.r * 1.45) top = Math.max(top, pk.h * (1 - d / (pk.r * 1.45)) ** 1.25); }
      top = Math.max(dl < 13 ? 1.2 : 0, top * Math.min(1, (dl - 8) / 5, (85 - dl) / 10, (78 - (y - g[1])) / 14, (74 - Math.abs(x - g[0] - (y - g[1]))) / 14));
      if (top >= 0.7) H.set(key(x, y), top);
    }
    // foothills: the slopes run on out into the gap and meet the island, so the range is joined to the terrain
    const isl = (k) => town.cells.has(k) || town.scenery.has(k), near = new Set(), D4 = [[1, 0], [-1, 0], [0, 1], [0, -1]];
    let ring = [...town.scenery.keys(), ...town.cells.keys()];
    for (let i = 0; i < 4; i++) { const nx = []; for (const k of ring) { const [x, y] = k.split(",").map(Number); for (const [a, b] of D4) { const nk = key(x + a, y + b); if (!near.has(nk) && !isl(nk)) { near.add(nk); nx.push(nk); } } } ring = nx; }
    for (let i = 0; i < 40; i++) {
      let grew = false;
      for (const [k, h] of [...H]) { const [x, y] = k.split(",").map(Number); for (const [a, b] of D4) { const nk = key(x + a, y + b); if (isl(nk) || !behindTree(x + a - g[0], y + b - g[1]) || mountainZone(town.cells, town.grove, x + a, y + b) !== null && H.has(nk)) continue; const c = Math.max(h - 0.7 - (hash(x + a, y + b) % 100) / 100 * 0.5, 0); if (c >= 0.7 && c > (H.get(nk) ?? 0) + 0.01) { H.set(nk, c); grew = true; } } }
      if (!grew) break;
    }
    for (let pass = 0; pass < 60; pass++) { // no sheer faces anywhere: a column is never more than ~1.7 above a neighbour, the edge and the room clearance included
      let moved = false;
      for (const [k, h] of H) { const [x, y] = k.split(",").map(Number); let low = Infinity; for (const [a, b] of D4) low = Math.min(low, H.get(key(x + a, y + b)) ?? 0); const cap = low + 1.9 + (hash(x, y) % 100) / 100 * 0.5; if (h > cap) { H.set(k, Math.max(0.8, cap)); moved = true; } }
      if (!moved) break;
    }
    for (const [k, top0] of H) {
      const [x, y] = k.split(",").map(Number), X = wx(f, x), Z = wz(f, y), rock = hash(x, y) % 3;
      const top = Math.max(0.8, top0 * (0.9 + 0.3 * vnoise(x / 2.6 + 3, y / 2.6)) + 1.6 * (vnoise(x / 1.7, y / 1.7 + 8) - 0.45) * Math.min(1, top0 / 6)), h = base + 1 + top; // crags: every slope is broken up, no flat tops
      out.peaks.push({ p: [X, (h + base - 7) / 2, Z], s: [1.02, h - base + 7, 1.02], c: ["#7b7f8a", "#6c707c", "#8a8c93"][rock] });
      if (top > 13) { const sd = Math.min(top - 13 + 0.6, 6); out.peaks.push({ p: [X, h - sd / 2 + 0.02, Z], s: [1.04, sd, 1.04], c: ["#f5f9ff", "#e6f0fb", "#dbe9f8"][hash(x, y + 5) % 3] }); }
    }
  }
  if (town.grove) out.hero = { p: [wx(f, town.grove.spot[0]), topY(town.grove.z), wz(f, town.grove.spot[1])] };
  else if (spots[0]) out.hero = { p: [wx(f, spots[0][0]), base, wz(f, spots[0][1])] };
  // Several falls over the rim, spread round the island (5+ blocks apart), each with its own length, width and speed.
  const picked = [];
  if (town.t2) for (const [k, s] of town.scenery) if (s.mouth) {
    const [x, y] = xy(k), X = wx(f, x), Z = wz(f, y), r = hash(x * 3, y * 5);
    picked.push({ gx: X, gz: Z, x: X + s.mouth[0] * 0.58, z: Z + s.mouth[1] * 0.58, y: base + 0.3, axis: s.mouth[0] ? "x" : "z", len: 6 + (r % 5), w: 0.96, speed: 1 });
  }
  for (const e of [...onEdge].sort((a, b) => hash(Math.round(a.x * 3), Math.round(a.z * 3)) - hash(Math.round(b.x * 3), Math.round(b.z * 3)))) {
    if (town.t2 || picked.length >= 7 || picked.some((q) => Math.hypot(q.gx - e.x, q.gz - e.z) < 5)) continue;
    const r = hash(Math.round(e.x * 5), Math.round(e.z * 7));
    picked.push({ gx: e.x, gz: e.z, x: e.x + e.dx[0] * 0.58, z: e.z + e.dx[1] * 0.58, y: base + 0.3, axis: e.dx[0] ? "x" : "z", len: 5 + (r % 6), w: [0.96, 0.96, 0.62, 0.45][r % 4], speed: 0.8 + (r % 5) * 0.15 });
  }
  out.falls = picked;
  return out;
}

const hsl = (h, s, l) => `hsl(${h}, ${s}%, ${l}%)`;
const SWAY = new Set(["tree", "pine", "goldtree", "bush", "flowers"]);
// smooth value noise in 0..1 from the shared integer hash
function vnoise(x, y) {
  const x0 = Math.floor(x), y0 = Math.floor(y), fx = x - x0, fy = y - y0, sx = fx * fx * (3 - 2 * fx), sy = fy * fy * (3 - 2 * fy);
  const r = (a, b) => (hash(a + 101, b + 57) % 1000) / 1000;
  return (r(x0, y0) * (1 - sx) + r(x0 + 1, y0) * sx) * (1 - sy) + (r(x0, y0 + 1) * (1 - sx) + r(x0 + 1, y0 + 1) * sx) * sy;
}
function asset(out, kind, X, y, Z, n) {
  const b = (px, py, pz, sx, sy, sz, c, glow) => (glow ? out.glow : SWAY.has(kind) ? out.sway : out.solid).push({ p: [X + px, y + py, Z + pz], s: [sx, sy, sz], c });
  const g = 120 + (n % 5) * 6, jit = ((n >>> 3) % 5) * 0.06;
  if (kind === "tree") { b(0, 0.45, 0, 0.25, 0.9, 0.25, "#6b4a2f"); b(0, 1.15, 0, 0.9 + jit, 0.7, 0.9 + jit, hsl(g, 52, 38)); b(0, 1.7, 0, 0.6, 0.5, 0.6, hsl(g, 55, 44)); }
  else if (kind === "pine") { b(0, 0.3, 0, 0.2, 0.6, 0.2, "#5a3d28"); b(0, 0.8, 0, 0.9, 0.4, 0.9, hsl(150, 45, 26)); b(0, 1.2, 0, 0.65, 0.4, 0.65, hsl(150, 45, 30)); b(0, 1.6, 0, 0.35, 0.4, 0.35, hsl(150, 45, 34)); }
  else if (kind === "goldtree") { b(0, 0.45, 0, 0.25, 0.9, 0.25, "#6b4a2f"); b(0, 1.2, 0, 1.0, 0.8, 1.0, "#e0a93a"); b(0, 1.75, 0, 0.6, 0.4, 0.6, "#f2c14e"); }
  else if (kind === "bush") { b(0, 0.3, 0, 0.8, 0.6, 0.8, hsl(160, 45, 24)); b(0.2, 0.65, 0.1, 0.16, 0.16, 0.16, "#e0384a"); b(-0.2, 0.45, 0.3, 0.16, 0.16, 0.16, "#e0384a"); }
  else if (kind === "flowers") for (let i = 0; i < 4; i++) b(Math.sin(i * 2 + n) * 0.3, 0.15, Math.cos(i * 2 + n) * 0.3, 0.14, 0.3, 0.14, ["#ffe94a", "#ff9bd2", "#fff2a0", "#9bd2ff"][(n + i) % 4]);
  else if (kind === "boulder") { b(0, 0.22, 0, 0.7, 0.44, 0.55, "#8a8d90"); b(0.35, 0.12, 0.2, 0.35, 0.25, 0.35, "#6f7377"); }
  else if (kind === "shroom") { b(0, 0.15, 0, 0.12, 0.3, 0.12, "#f4eee0"); b(0, 0.38, 0, 0.4, 0.14, 0.4, "#d63c3c"); }
  else if (kind === "lamppost") { b(0, 0.6, 0, 0.08, 1.2, 0.08, "#3a3f4f"); b(0, 1.3, 0, 0.26, 0.26, 0.26, "#ffd84a", true); }
  else if (kind === "bench") { b(0, 0.22, 0, 0.9, 0.1, 0.36, "#9b6a3c"); b(0, 0.5, -0.15, 0.9, 0.4, 0.08, "#8a552c"); b(-0.38, 0.1, 0, 0.08, 0.2, 0.3, "#5a3d28"); b(0.38, 0.1, 0, 0.08, 0.2, 0.3, "#5a3d28"); }
  else if (kind === "barrel") { b(-0.15, 0.25, 0, 0.4, 0.5, 0.4, "#9b6a3c"); b(-0.15, 0.3, 0, 0.44, 0.06, 0.44, "#4a4f5a"); b(0.25, 0.2, 0.2, 0.34, 0.4, 0.34, "#a8743f"); }
  else if (kind === "haystack") { b(0, 0.3, 0, 0.9, 0.6, 0.7, "#e0b94a"); b(0, 0.7, 0, 0.6, 0.3, 0.5, "#efcf6a"); }
  else if (kind === "signpost") { b(0, 0.55, 0, 0.1, 1.1, 0.1, "#6b4a2f"); b(0.2, 0.95, 0, 0.55, 0.22, 0.06, "#c58a52"); b(-0.15, 0.7, 0, 0.45, 0.2, 0.06, "#b97a45"); }
  else if (kind === "well") { b(0, 0.3, 0, 0.8, 0.6, 0.8, "#9a9a9a"); b(0, 0.62, 0, 0.5, 0.06, 0.5, "#2fb6f0", true); b(-0.38, 0.9, 0, 0.06, 0.7, 0.06, "#6b4a2f"); b(0.38, 0.9, 0, 0.06, 0.7, 0.06, "#6b4a2f"); b(0, 1.28, 0, 0.9, 0.08, 0.5, "#8a552c"); }
}
