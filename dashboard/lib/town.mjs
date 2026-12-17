// Block map of the worker town: a dungeon grown outwards from the sleeping hall.
// A cell is "x,y" -> { z (height level), room, blocked, prop, bed }.
export const key = (x, y) => `${x},${y}`;
const SIDES = [[1, 0], [0, 1], [-1, 0], [0, -1]];
// Rooms differ in size and outline: halls, long galleries, cut-corner chambers and rough caves.
const SHAPES = [
  { w: 5, d: 5, cut: 0 }, { w: 7, d: 7, cut: 2, cave: true }, { w: 7, d: 4, cut: 0 }, { w: 5, d: 5, cut: 1 },
  { w: 4, d: 7, cut: 0 }, { w: 6, d: 6, cut: 2 }, { w: 6, d: 5, cut: 1, cave: true },
];
// The 3D island uses `wide`: bigger rooms, longer trails and more furniture. The classic town keeps the original sizes.
const WIDE_SHAPES = [
  { w: 10, d: 10, cut: 0 }, { w: 12, d: 12, cut: 3, cave: true }, { w: 12, d: 8, cut: 0 }, { w: 10, d: 10, cut: 1 },
  { w: 8, d: 12, cut: 0 }, { w: 11, d: 11, cut: 2 }, { w: 11, d: 9, cut: 1, cave: true },
];

function seeded(seed) { // same town on every load
  return () => (seed = (seed * 48271) % 2147483647) / 2147483647;
}

// House footprints as a predicate over (dx, dy); the cross through the middle is kept by the callers.
function keepOf(kind, w, d, qx, qy) {
  const cy = Math.floor(d / 2);
  return (dx, dy) => {
    const x = qx ? w - 1 - dx : dx, y = qy ? d - 1 - dy : dy;
    if (kind === "L") return !(x < Math.floor(w * 0.45) && y < Math.floor(d * 0.45));
    if (kind === "T") return y <= cy || (x >= Math.floor(w * 0.3) && x < Math.ceil(w * 0.7));
    if (kind === "plus") return !((x < Math.ceil(w * 0.3) || x >= Math.floor(w * 0.7)) && (y < Math.ceil(d * 0.3) || y >= Math.floor(d * 0.7)));
    if (kind === "stagger") return (x < w * 0.7 && y < d * 0.65) || (x >= w * 0.3 && y >= d * 0.35);
    return true;
  };
}
const KINDS3 = ["L", null, "T", "plus", "stagger", null, null]; // t3: house footprints for t1's rooms, trimmed after placement

function outline({ w, d, cut = 0, cave, kind, id }, rand, det = false) {
  const cx = Math.floor(w / 2), cy = Math.floor(d / 2), cells = [];
  // House-like footprints (t2): L, T, plus and staggered wings. The cross is always kept, so every door still reaches the middle.
  const hh = typeof id === "number" ? hash(id * 7 + w, d * 3 + 1) : 0, qx = kind ? (det ? hh % 2 === 0 : rand() < 0.5) : false, qy = kind ? (det ? (hh >>> 3) % 2 === 0 : rand() < 0.5) : false; // drawn only for kinds, so t1 and the classic town keep their random stream
  const keep = keepOf(kind, w, d, qx, qy);
  for (let dx = 0; dx < w; dx++) for (let dy = 0; dy < d; dy++) {
    const corner = Math.min(dx, w - 1 - dx) + Math.min(dy, d - 1 - dy);
    const cross = dx === cx || dy === cy; // always kept and never blocked: it links the doors to the middle
    if (kind && !cross && !keep(dx, dy)) continue;
    if (!cross && (corner < cut || (cave && corner === cut && rand() < 0.5))) continue;
    const edge = Math.min(dx, w - 1 - dx, dy, d - 1 - dy);
    // t2 rooms have no fixed shape: coves and bays are bitten out of the edge in 2x2 chunks, like a house that hugs the ground around it
    if (!det && typeof id === "number" && !cross && edge <= 1 && hash((dx >> 1) + id * 13, (dy >> 1) + w * 5) % 100 < (edge === 0 ? 46 : 22)) continue;
    cells.push({ dx, dy, cross });
  }
  if (!det && typeof id === "number") { // drop cells cut off from the rest
    const have = new Set(cells.map((c) => c.dx + "," + c.dy));
    for (let again = true; again;) { again = false; for (const c of cells) if (!c.cross && have.has(c.dx + "," + c.dy) && ![[1, 0], [-1, 0], [0, 1], [0, -1]].some(([a, b]) => have.has(c.dx + a + "," + (c.dy + b)))) { have.delete(c.dx + "," + c.dy); again = true; } }
    return cells.filter((c) => have.has(c.dx + "," + c.dy));
  }
  return cells;
}

// The middle of a room's side, where a trail leaves or arrives.
const door = (r, [sx, sy]) => [r.x + (sx ? (sx > 0 ? r.w - 1 : 0) : Math.floor(r.w / 2)), r.y + (sy ? (sy > 0 ? r.d - 1 : 0) : Math.floor(r.d / 2))];

// A trail from one door to another with up to one sideways bend half way.
function trailCells(from, to, [sx, sy]) {
  const along = sx ? 0 : 1, across = 1 - along, out = [], at = [...from];
  const walk = (axis, target) => { while (at[axis] !== target) { at[axis] += Math.sign(target - at[axis]); out.push([...at]); } };
  walk(along, from[along] + (sx || sy) * Math.floor(Math.abs(to[along] - from[along]) / 2));
  walk(across, to[across]);
  walk(along, to[along]);
  return out.slice(0, -1); // the last step is the door itself
}

// t2 footprints: houses with wings, a T, a plus, staggered blocks, cut-corner halls and a cave
const T2_SHAPES = [
  { w: 15, d: 15, kind: "L" }, { w: 17, d: 17, cut: 4, cave: true }, { w: 16, d: 12, kind: "T" }, { w: 15, d: 15, kind: "plus" },
  { w: 13, d: 16, kind: "stagger" }, { w: 16, d: 16, cut: 4 }, { w: 15, d: 14, kind: "L" }, { w: 16, d: 16, kind: "stagger" }, { w: 15, d: 15, cut: 2 },
];

// mode: false = t1 (wide island, flat meadow), true = t2 (its own arrangement + terrain), "t3" = t1's arrangement with every t2 feature
export function buildTown(count, wide = false, mode = false, bedCount = count) {
  const t2 = Boolean(mode), own = mode === true; // t2 = the new terrain, water, details and heights; own = t2's own room arrangement
  if (t2) wide = true; // t2 = the second island: taller rooms, hills, connected rivers, still lakes and ponds (t1 is wide without t2)
  const shapes = own ? T2_SHAPES : wide ? WIDE_SHAPES : SHAPES, gaps = own ? [8, 11] : wide ? [9, 12] : [3, 5];
  const rand = seeded(own ? 21 : 7), int = (a, b) => a + Math.floor(rand() * (b - a + 1));
  const cells = new Map();
  const near = (x, y, reach, ignore) => {
    for (let i = -reach; i <= reach; i++) for (let j = -reach; j <= reach; j++) {
      const cell = cells.get(key(x + i, y + j));
      if (cell && cell.room !== ignore) return true;
    }
    return false;
  };
  // Big t2 rooms follow the ground: the floor steps up one level on one side and down on the other (never more than one level between neighbours, and flat at the doors)
  const fill = (room, shape, slope = false) => {
    const hh = hash(typeof room.id === "number" ? room.id * 5 + 1 : 0, room.w * 3 + room.d), sx = hh % 2 ? 1 : -1, sy = (hh >>> 2) % 2 ? 1 : -1, cx = Math.floor(room.w / 2), cy = Math.floor(room.d / 2);
    for (const c of shape) {
      let off = 0;
      if (slope) {
        const proj = (c.dx - cx) * sx + (c.dy - cy) * sy, door = c.cross && (Math.abs(c.dx - cx) >= cx - 2 || Math.abs(c.dy - cy) >= cy - 2);
        off = door ? 0 : Math.max(-2, Math.min(2, Math.round(proj / (room.w * 0.27)))); // up to two levels, so big rooms follow hills and hollows
        if (room.z + off < 0) off = 0;
      }
      cells.set(key(room.x + c.dx, room.y + c.dy), { z: room.z + off, room: room.id });
    }
    room.spot = [room.x + Math.floor(room.w / 2), room.y + Math.floor(room.d / 2)];
  };

  // The hall holds one bed per bot (including multi-task bots), on every other block.
  const totalBeds = Math.max(count, bedCount || 0);
  const perRow = Math.max(2, Math.ceil(Math.sqrt(totalBeds))), bedRows = Math.max(2, Math.ceil(totalBeds / perRow));
  const stride = own ? 3 : 2, hall = { id: "quarters", w: perRow * stride + (own ? 4 : 1), d: bedRows * stride + (own ? 4 : 1), z: t2 ? 3 : wide ? 2 : 1, cut: own ? 2 : 1 };
  hall.x = -Math.floor(hall.w / 2); hall.y = -Math.floor(hall.d / 2);
  fill(hall, outline(hall, rand, !own));
  const beds = Array.from({ length: totalBeds }, (_, i) => [hall.x + (own ? 3 : 1) + (i % perRow) * stride, hall.y + (own ? 3 : 1) + Math.floor(i / perRow) * stride]);
  beds.forEach(([x, y], i) => { const c = cells.get(key(x, y)); if (c) c.bed = i; });

  // wide island: a clearing behind the hall for the big cherry tree. Rooms never go behind it (its canopy would hide them) but ring it on the other sides.
  let grove = null;
  if (wide) { grove = { id: "grove", w: 7, d: 7, cut: 2, cave: true, z: t2 ? 1 : hall.z, x: hall.x - 12, y: hall.y - 12 }; fill(grove, outline(grove, rand, !own)); }
  const placed = [hall], rooms = [];
  for (let id = 0; id < count; id++) {
    const spec = shapes[id % shapes.length];
    let best = null;
    for (let attempt = 0; attempt < 4000 && !(best && attempt > 300); attempt++) {
      const parent = placed[int(0, placed.length - 1)], side = SIDES[int(0, 3)], [sx, sy] = side;
      const gap = int(gaps[0], gaps[1] + Math.floor(attempt / 200)), slide = int(-4, 4);
      const room = { ...spec, id, z: Math.max(0, Math.min(3, parent.z + int(-1, 1))) };
      const from = door(parent, side);
      room.x = sx ? from[0] + (sx > 0 ? gap + 1 : -gap - room.w) : from[0] - Math.floor(room.w / 2) + slide;
      room.y = sy ? from[1] + (sy > 0 ? gap + 1 : -gap - room.d) : from[1] - Math.floor(room.d / 2) + slide;
      // Stay compact and wider than tall on screen (screen x follows x-y, screen y follows x+y).
      const mx = room.x + room.w / 2, my = room.y + room.d / 2;
      if (grove && Math.hypot(mx - grove.spot[0], my - grove.spot[1]) < 17) continue; // keep clear of the lake
      if (grove && mx + my < grove.spot[0] + grove.spot[1] + 2 && Math.abs(mx - my - (grove.spot[0] - grove.spot[1])) < 17) continue;
      // wide island: rooms step up or down by up to two levels, but a room in front of its parent never rises above it, so nothing is hidden
      if (wide) { const front = mx + my > parent.x + parent.w / 2 + parent.y + parent.d / 2, dz = t2 ? (front ? int(-3, 0) : int(-1, 3)) : (front ? int(-2, 0) : int(-1, 2)); room.z = Math.max(0, Math.min(t2 ? 7 : 5, parent.z + dz)); }
      const score = (mx - my) ** 2 + 2.2 * (mx + my) ** 2;
      if (best && score >= best.score) continue;
      const shape = outline(room, rand, !own);
      if (shape.some((c) => near(room.x + c.dx, room.y + c.dy, 2))) continue;
      const trail = trailCells(from, door(room, [-sx, -sy]), side);
      if (trail.some(([x, y], i) => near(x, y, 1, i < 2 ? parent.id : undefined))) continue;
      best = { score, room, shape, trail, parent };
    }
    const { room, trail, parent } = best;
    let shape = best.shape;
    if (t2 && !own && KINDS3[id % 7]) { // t3: the room was placed with its full footprint (so the layout matches t1), then trimmed into a house shape
      const kd = KINDS3[id % 7], hh = hash(id * 7 + room.w, room.d * 3 + 1), keep = keepOf(kd, room.w, room.d, hh % 2 === 0, (hh >>> 3) % 2 === 0);
      shape = shape.filter((c) => c.cross || keep(c.dx, c.dy));
    }
    fill(room, shape, false); // t2 rooms are flat inside; they sit on a plinth above the ground
    trail.forEach(([x, y], i) => cells.set(key(x, y), { z: Math.round(parent.z + (room.z - parent.z) * (i + 1) / (trail.length + 1)), room: null }));
    furnish(room, shape, cells, rand, own ? 26 : wide ? 16 : 6, own);
    placed.push(room);
    rooms.push(room);
  }
  return { cells, rooms, quarters: hall, beds, grove, t2, scenery: t2 ? landscapeT2(cells, grove, own) : landscape(cells, wide, grove) };
}

export const hash = (x, y) => { const n = Math.imul(x * 374761393 + y * 668265263, 1274126177); return (n ^ (n >>> 16)) >>> 0; };

// Ground one level below the town, two blocks around everything walkable: ponds, trees and clutter. Never walked on.
function landscape(cells, wide = false, grove = null) {
  const reach = wide ? 5 : 2, around = wide ? 7 : 3;
  const scenery = new Map();
  const ASSETS = wide ? ["tree", "pine", "goldtree", "bush", "flowers", "boulder", "shroom", "pine", "tree", "flowers", "bench", "barrel", "haystack", "signpost", "bush", "flowers"] : ["tree", "pine", "goldtree", "bush", "flowers", "boulder", "shroom", "pine", "tree", "flowers"];
  for (const k of cells.keys()) {
    const [x, y] = k.split(",").map(Number);
    for (let i = -reach; i <= reach; i++) for (let j = -reach; j <= reach; j++) {
      const a = x + i, b = y + j;
      if (Math.abs(i) + Math.abs(j) > around || cells.has(key(a, b)) || scenery.has(key(a, b))) continue;
      const lake = grove && Math.hypot(a - grove.spot[0], b - grove.spot[1]) <= 6.6, water = lake || hash(Math.floor(a / 4), Math.floor(b / 4)) % 10 < 3, n = hash(a, b);
      // anything tall right in front of a floor would hide it
      const hides = [1, 2, 3].some((s) => cells.has(key(a - s, b - s)) || cells.has(key(a - s + 1, b - s)) || cells.has(key(a - s, b - s + 1)));
      const onTrail = [[1, 0], [-1, 0], [0, 1], [0, -1]].some(([c, d]) => cells.get(key(a + c, b + d))?.room === null);
      let asset = null;
      if (!water && onTrail && n % 5 === 0) asset = "lamppost";
      else if (!water && n % 97 === 1) asset = "well";
      else if (!water && n % 100 < (wide ? 46 : 38)) asset = ASSETS[(n >>> 8) % ASSETS.length];
      if (hides && !["flowers", "shroom", "bush", "bench", "barrel", "signpost"].includes(asset)) asset = null;
      scenery.set(key(a, b), { water, asset, lake: Boolean(lake) });
    }
  }
  return scenery;
}

// Desk beside the middle, the job's furniture round the edges (slots t0.. are tallest first, so they go at the back),
// clutter in groves and a raised ledge in one corner of built rooms.
function furnish(room, shape, cells, rand, most, sloped = false) {
  const [cx, cy] = room.spot;
  const free = shape.filter((c) => !c.cross).map((c) => ({ x: room.x + c.dx, y: room.y + c.dy }));
  const place = (spot, prop) => { Object.assign(cells.get(key(spot.x, spot.y)), { blocked: true, prop }); free.splice(free.indexOf(spot), 1); };
  place(free.find((c) => c.x === cx - 1 && c.y === cy - 1) || free[0], "desk");
  // the ring round the work spot stays clear, so others can always walk round whoever stands there
  for (let i = free.length - 1; i >= 0; i--) if (Math.abs(free[i].x - cx) <= 1 && Math.abs(free[i].y - cy) <= 1) free.splice(i, 1);
  free.sort((a, b) => a.x + a.y - b.x - b.y);
  const count = Math.min(most, Math.ceil(free.length * (most > 6 ? 0.5 : 0.55)));
  for (let i = 0; i < count && free.length; i++) place(free[i < 3 ? 0 : Math.floor(rand() * free.length)], `t${i}`);
  if (room.cave) for (const prop of ["crystal", "rock", "crystal"]) if (free.length) place(free[Math.floor(rand() * free.length)], prop);
  if (!room.cave && !sloped) for (const c of shape) {
    const x = room.x + c.dx, y = room.y + c.dy;
    if (!c.cross && x > cx && y < cy) cells.get(key(x, y)).z += 1;
  }
}

// Four isometric directions only, one block at a time, at most one level up or down.
export function neighbors(cells, [x, y]) {
  const z = cells.get(key(x, y)).z;
  return SIDES.map(([i, j]) => [x + i, y + j]).filter(([a, b]) => {
    const cell = cells.get(key(a, b));
    return cell && !cell.blocked && Math.abs(cell.z - z) <= 1;
  });
}

// Breadth-first shortest path; returns the steps after `from`. Cells in `avoid` are not crossed (the goal still counts).
export function findPath(cells, from, to, avoid) {
  const goal = key(...to), came = new Map([[key(...from), null]]), queue = [from];
  for (let i = 0; i < queue.length && !came.has(goal); i++) {
    for (const next of neighbors(cells, queue[i])) {
      const k = key(...next);
      if (!came.has(k) && (k === goal || !avoid?.has(k))) { came.set(k, queue[i]); queue.push(next); }
    }
  }
  const path = [];
  if (came.has(goal)) for (let at = to; came.get(key(...at)); at = came.get(key(...at))) path.unshift(at);
  return path;
}

// Every block of the trail (not part of any room) that `start` belongs to.
function trailFrom(cells, start) {
  const seen = new Set([key(...start)]), queue = [start];
  for (let i = 0; i < queue.length; i++) for (const next of neighbors(cells, queue[i])) {
    if (cells.get(key(...next)).room === null && !seen.has(key(...next))) { seen.add(key(...next)); queue.push(next); }
  }
  return seen;
}

const DETOUR = 8, YIELD_AFTER = 3, SQUEEZE_AFTER = 20;

// One tick: each bot { pos, target, wait } takes at most one hop, never onto another bot.
// They walk round each other where there is room, queue at a trail while someone is coming across it,
// and step aside when two meet head on. `target: null` means stay put.
export function stepBots(cells, bots) {
  const out = bots.map((b) => ({ ...b, from: b.pos, blocked: false }));
  const at = new Map(out.map((b, i) => [key(...b.pos), i]));
  const route = (b) => (b.target && key(...b.pos) !== key(...b.target) ? findPath(cells, b.pos, b.target) : []);
  const move = (i, to) => {
    const b = out[i];
    if (at.get(key(...b.pos)) === i) at.delete(key(...b.pos));
    at.set(key(...to), i);
    Object.assign(b, { pos: to, wait: 0 });
  };
  // whoever has waited longest goes first
  for (const i of out.map((_, i) => i).sort((a, b) => (out[b].wait || 0) - (out[a].wait || 0) || a - b)) {
    const b = out[i], direct = route(b);
    if (!direct.length) { b.wait = 0; continue; }
    const others = new Set(at.keys());
    others.delete(key(...b.pos));
    const around = findPath(cells, b.pos, b.target, others);
    let next = around.length && around.length <= direct.length + DETOUR ? around[0] : direct[0];
    const blocker = at.get(key(...next));
    const entering = cells.get(key(...next)).room === null && cells.get(key(...b.pos)).room !== null;
    const trail = entering && blocker === undefined && trailFrom(cells, next);
    const oncoming = trail && out.some((o, j) => j !== i && trail.has(key(...o.pos)) && route(o).some((c) => key(...c) === key(...next)));
    if (blocker === undefined && (!oncoming || (b.wait || 0) >= SQUEEZE_AFTER)) { move(i, next); continue; }
    b.blocked = true;
    b.wait = (b.wait || 0) + 1;
    if (blocker === undefined) continue; // queueing for the trail
    const theirs = route(out[blocker]);
    const headOn = theirs.some((c) => key(...c) === key(...b.pos));
    // head on: the later bot gives way first, the earlier one only if that did not clear it
    if (headOn && b.wait >= (i > blocker ? YIELD_AFTER : YIELD_AFTER * 2)) {
      const aside = neighbors(cells, b.pos).filter((c) => !at.has(key(...c)));
      const spot = aside.find((c) => !theirs.some((t) => key(...t) === key(...c))) || aside[0];
      if (spot) { move(i, spot); continue; }
    }
    // shortcut: a bot parked where there is no way round gets squeezed past, so nobody waits forever
    if (b.wait >= SQUEEZE_AFTER) move(i, next);
  }
  return out;
}

// ---- t2 landscape: still lakes, small ponds, and rivers that run between them and out over the rim ----
const DIRS = [[1, 0], [0, 1], [-1, 0], [0, -1]];
const OPEN = ["flowers", "flowers", "boulder", "shroom", "flowers", "bench", "signpost"];
const ASSETS2 = ["tree", "pine", "goldtree", "bush", "flowers", "boulder", "shroom", "pine", "tree", "flowers", "bench", "barrel", "haystack", "signpost", "bush", "flowers", "tree", "pine"];

// Cheapest path from any source cell to the first goal cell; cost(key, cell) returns null for a blocked cell.
function route(scenery, sources, isGoal, cost) {
  const dist = new Map(), prev = new Map(), done = new Set(), open = [];
  for (const k of sources) { dist.set(k, 0); open.push(k); }
  while (open.length) {
    let bi = 0;
    for (let i = 1; i < open.length; i++) if (dist.get(open[i]) < dist.get(open[bi])) bi = i;
    const k = open.splice(bi, 1)[0];
    if (done.has(k)) continue;
    done.add(k);
    if (dist.get(k) > 0 && isGoal(k)) { const path = []; for (let c = k; c !== undefined; c = prev.get(c)) path.push(c); return path.reverse(); }
    const [a, b] = k.split(",").map(Number);
    for (const [i, j] of DIRS) {
      const nk = key(a + i, b + j), s = scenery.get(nk);
      if (!s || done.has(nk)) continue;
      const c = cost(nk, s);
      if (c == null) continue;
      const nd = dist.get(k) + c;
      if (!dist.has(nk) || nd < dist.get(nk)) { dist.set(nk, nd); prev.set(nk, k); open.push(nk); }
    }
  }
  return null;
}

function vnoise(x, y) { // smooth 0..1 noise from the shared hash
  const x0 = Math.floor(x), y0 = Math.floor(y), fx = x - x0, fy = y - y0, sx = fx * fx * (3 - 2 * fx), sy = fy * fy * (3 - 2 * fy), r = (a, b) => (hash(a + 31, b + 77) % 1000) / 1000;
  return (r(x0, y0) * (1 - sx) + r(x0 + 1, y0) * sx) * (1 - sy) + (r(x0, y0 + 1) * (1 - sx) + r(x0 + 1, y0 + 1) * sx) * sy;
}
// The mountain range's footing: the half-plane behind the tree's lake (the lake is its boundary), clear of every room by 3 cells. Returns the distance from the tree, or null.
// Behind the tree, and further round the island's left flank (screen left), so the range wraps that side too.
export const behindTree = (dx, dy) => dx + dy < Math.max(0, dy - dx) * 0.55 || (dx < -8 && dy > -6 && dy < 78);
export function mountainZone(cells, grove, x, y) {
  if (!grove) return null;
  const dx = x - grove.spot[0], dy = y - grove.spot[1], dl = Math.hypot(dx, dy);
  if (!behindTree(dx, dy) || dl < 8 || dl > 85 || Math.abs(dx - dy) > 74) return null;
  for (let a = -3; a <= 3; a++) for (let b = -3; b <= 3; b++) if (cells.has(key(x + a, y + b))) return null;
  return dl;
}
function landscapeT2(cells, grove, snug = false) {
  const reach = snug ? 4 : 6, around = snug ? 6 : 9, scenery = new Map();
  for (const k of cells.keys()) {
    const [x, y] = k.split(",").map(Number);
    for (let i = -reach; i <= reach; i++) for (let j = -reach; j <= reach; j++) {
      const a = x + i, b = y + j;
      if (Math.abs(i) + Math.abs(j) > around || cells.has(key(a, b)) || scenery.has(key(a, b))) continue;
      scenery.set(key(a, b), { water: false, asset: null, kind: null, lake: false });
    }
  }
  const nearTown = (a, b, r) => { for (let i = -r; i <= r; i++) for (let j = -r; j <= r; j++) if (cells.has(key(a + i, b + j))) return true; return false; };
  const nearWater = (a, b, r) => { for (let i = -r; i <= r; i++) for (let j = -r; j <= r; j++) if (scenery.get(key(a + i, b + j))?.water) return true; return false; };
  const voidDir = (a, b) => DIRS.find(([i, j]) => !scenery.has(key(a + i, b + j)) && !cells.has(key(a + i, b + j)));
  const makeWater = (k, kind, flow) => { const s = scenery.get(k); if (s && !s.water) { s.water = true; s.kind = kind; s.lake = kind !== "river"; if (flow) s.flow = flow; } };
  const xyOf = (k) => k.split(",").map(Number);

  // lakes: one round the cherry grove, one big one far from every room
  const lakeCells = (cx, cy, r, kind, bound) => { const out = []; for (const [k, s] of scenery) { const [a, b] = xyOf(k); if (!s.water && Math.hypot(a - cx, b - cy) <= r + ((hash(a, b) % 100) / 100 - 0.5) * 1.2 && (!bound || !nearTown(a, b, bound))) { makeWater(k, kind); out.push(k); } } return out; };
  const lake1 = grove ? lakeCells(grove.spot[0], grove.spot[1], 6.4, "lake", 0) : [];
  let best = null;
  for (const [k] of scenery) {
    const [a, b] = xyOf(k);
    if (nearTown(a, b, 3) || voidDir(a, b) || (grove && Math.hypot(a - grove.spot[0], b - grove.spot[1]) < 12)) continue;
    let room = 0; while (room < 9 && !nearTown(a, b, room + 1)) room++;
    const score = room + (hash(a, b) % 100) / 100;
    if (!best || score > best.score) best = { score, a, b };
  }
  const lake2 = best ? lakeCells(best.a, best.b, 3.2, "lake", 2) : [];

  // rivers: grove lake -> big lake -> rim, plus one more out from each lake by a different way (falls over the rim at the end)
  const used = new Set(), rivers = [];
  const carve = (path) => {
    const land = path.filter((k) => !scenery.get(k).water);
    if (!land.length) return;
    land.forEach((k, i) => {
      const nxt = path[path.indexOf(k) + 1], [a, b] = xyOf(k);
      const to = nxt ? xyOf(nxt) : (() => { const d = voidDir(a, b); return d ? [a + d[0], b + d[1]] : [a + 1, b]; })();
      makeWater(k, "river", [to[0] - a, to[1] - b]);
      used.add(k);
      if (!nxt) { const d = voidDir(a, b); if (d) scenery.get(k).mouth = d; }
      if (i % 7 < 3) for (const [pi, pj] of [[-(to[1] - b), to[0] - a]]) { // wider stretch: a second bank cell
        const sk = key(a + pi, b + pj), s = scenery.get(sk);
        if (s && !s.water && !nearTown(a + pi, b + pj, 1)) { makeWater(sk, "river", [to[0] - a, to[1] - b]); s.wide = true; used.add(sk); const ex = [a + pi + to[0] - a, b + pj + to[1] - b]; if (!scenery.has(key(...ex)) && !cells.has(key(...ex))) s.mouth = [to[0] - a, to[1] - b]; }
      }
    });
  };
  const costOf = (avoidUsed, lakeCost, clear = 1) => (k, s) => {
    const [a, b] = xyOf(k);
    if (s.water) return s.kind === "lake" ? lakeCost : s.kind === "river" ? 1 : null;
    if (nearTown(a, b, clear)) return null;
    let c = 1 + (hash(a, b) % 100) / 55;
    if (avoidUsed) for (let i = -2; i <= 2; i++) for (let j = -2; j <= 2; j++) if (used.has(key(a + i, b + j))) c += 3;
    return c;
  };
  const isRim = (k) => { const [a, b] = xyOf(k), s = scenery.get(k); return !s.water && Boolean(voidDir(a, b)) && !nearTown(a, b, 0); };
  const run = (sources, goal, avoid, lakeCost) => { if (!sources.length) return; const path = route(scenery, sources, goal, costOf(avoid, lakeCost, 1)) || route(scenery, sources, goal, costOf(avoid, lakeCost, 0)); if (path) { carve(path); rivers.push(path); } }; // squeeze past a room's edge only when there is no other way
  if (lake1.length && lake2.length) run(lake1, (k) => scenery.get(k).kind === "lake" && lake2.includes(k), false, 0.3);
  const farRim = (k) => isRim(k) && (!grove || Math.hypot(xyOf(k)[0] - grove.spot[0], xyOf(k)[1] - grove.spot[1]) >= 20); // long rivers: out to a rim far from the lake
  run(lake2.length ? lake2 : lake1, lake2.length ? isRim : farRim, false, 0.3);
  if (lake1.length) { const before = rivers.length; run(lake1, farRim, true, 6); if (rivers.length === before) run(lake1, isRim, true, 6); }
  run(lake2, isRim, true, 6);

  // small ponds, still, on open ground away from everything else
  let made = 0;
  for (let n = 0; n < 400 && made < 12; n++) {
    const keys = [...scenery.keys()], k = keys[hash(n * 7 + 3, n * 13 + 1) % keys.length], [a, b] = xyOf(k), s = scenery.get(k);
    if (s.water || nearTown(a, b, 3) || nearWater(a, b, 3) || voidDir(a, b)) continue;
    makeWater(k, "pond"); made++;
    for (const [i, j] of DIRS) if (hash(a + i * 5, b + j * 9) % 100 < 45 && !nearTown(a + i, b + j, 2) && !voidDir(a + i, b + j)) makeWater(key(a + i, b + j), "pond");
  }

  // props
  for (const [k, s] of scenery) {
    if (s.water) continue;
    const [a, b] = xyOf(k), n = hash(a, b);
    const hides = [1, 2, 3].some((m) => cells.has(key(a - m, b - m)) || cells.has(key(a - m + 1, b - m)) || cells.has(key(a - m, b - m + 1)));
    const onTrail = DIRS.some(([c, d]) => cells.get(key(a + c, b + d))?.room === null);
    let asset = null;
    if (onTrail && n % 5 === 0) asset = "lamppost";
    else if (n % 97 === 1) asset = "well";
    else { // woods in some patches, open meadow with only flowers and rocks in others
      const f = vnoise(a / 6, b / 6), open = f < 0.42, wood = f > 0.6, pct = n % 100;
      if (open) asset = pct < 4 ? OPEN[(n >>> 8) % OPEN.length] : null;
      else if (wood ? pct < 34 : pct < 7) asset = ASSETS2[(n >>> 8) % ASSETS2.length];
    }
    if ((hides || nearTown(a, b, 2)) && !["flowers", "shroom", "lamppost"].includes(asset)) asset = null; // a clear apron round every room and trail so they read at a glance
    s.asset = asset;
  }
  return scenery;
}
