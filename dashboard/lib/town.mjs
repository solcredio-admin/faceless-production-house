// Block map of the worker town: a dungeon grown outwards from the sleeping hall.
// A cell is "x,y" -> { z (height level), room, blocked, prop, bed }.
export const key = (x, y) => `${x},${y}`;
const SIDES = [[1, 0], [0, 1], [-1, 0], [0, -1]];
// Rooms differ in size and outline: halls, long galleries, cut-corner chambers and rough caves.
const SHAPES = [
  { w: 5, d: 5, cut: 0 }, { w: 7, d: 7, cut: 2, cave: true }, { w: 7, d: 4, cut: 0 }, { w: 5, d: 5, cut: 1 },
  { w: 4, d: 7, cut: 0 }, { w: 6, d: 6, cut: 2 }, { w: 6, d: 5, cut: 1, cave: true },
];

function seeded(seed) { // same town on every load
  return () => (seed = (seed * 48271) % 2147483647) / 2147483647;
}

function outline({ w, d, cut, cave }, rand) {
  const cx = Math.floor(w / 2), cy = Math.floor(d / 2), cells = [];
  for (let dx = 0; dx < w; dx++) for (let dy = 0; dy < d; dy++) {
    const corner = Math.min(dx, w - 1 - dx) + Math.min(dy, d - 1 - dy);
    const cross = dx === cx || dy === cy; // always kept and never blocked: it links the doors to the middle
    if (!cross && (corner < cut || (cave && corner === cut && rand() < 0.5))) continue;
    cells.push({ dx, dy, cross });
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

export function buildTown(count) {
  const rand = seeded(7), int = (a, b) => a + Math.floor(rand() * (b - a + 1));
  const cells = new Map();
  const near = (x, y, reach, ignore) => {
    for (let i = -reach; i <= reach; i++) for (let j = -reach; j <= reach; j++) {
      const cell = cells.get(key(x + i, y + j));
      if (cell && cell.room !== ignore) return true;
    }
    return false;
  };
  const fill = (room, shape) => {
    for (const c of shape) cells.set(key(room.x + c.dx, room.y + c.dy), { z: room.z, room: room.id });
    room.spot = [room.x + Math.floor(room.w / 2), room.y + Math.floor(room.d / 2)];
  };

  // The hall holds one bed per bot, on every other block.
  const perRow = Math.max(2, Math.ceil(Math.sqrt(count))), bedRows = Math.max(2, Math.ceil(count / perRow));
  const hall = { id: "quarters", w: perRow * 2 + 1, d: bedRows * 2 + 1, z: 1, cut: 1 };
  hall.x = -Math.floor(hall.w / 2); hall.y = -Math.floor(hall.d / 2);
  fill(hall, outline(hall, rand));
  const beds = Array.from({ length: count }, (_, i) => [hall.x + 1 + (i % perRow) * 2, hall.y + 1 + Math.floor(i / perRow) * 2]);
  beds.forEach(([x, y], i) => { cells.get(key(x, y)).bed = i; });

  const placed = [hall], rooms = [];
  for (let id = 0; id < count; id++) {
    const spec = SHAPES[id % SHAPES.length];
    let best = null;
    for (let attempt = 0; attempt < 4000 && !(best && attempt > 300); attempt++) {
      const parent = placed[int(0, placed.length - 1)], side = SIDES[int(0, 3)], [sx, sy] = side;
      const gap = int(3, 5 + Math.floor(attempt / 200)), slide = int(-4, 4);
      const room = { ...spec, id, z: Math.max(0, Math.min(3, parent.z + int(-1, 1))) };
      const from = door(parent, side);
      room.x = sx ? from[0] + (sx > 0 ? gap + 1 : -gap - room.w) : from[0] - Math.floor(room.w / 2) + slide;
      room.y = sy ? from[1] + (sy > 0 ? gap + 1 : -gap - room.d) : from[1] - Math.floor(room.d / 2) + slide;
      // Stay compact and wider than tall on screen (screen x follows x-y, screen y follows x+y).
      const mx = room.x + room.w / 2, my = room.y + room.d / 2, score = (mx - my) ** 2 + 2.2 * (mx + my) ** 2;
      if (best && score >= best.score) continue;
      const shape = outline(room, rand);
      if (shape.some((c) => near(room.x + c.dx, room.y + c.dy, 2))) continue;
      const trail = trailCells(from, door(room, [-sx, -sy]), side);
      if (trail.some(([x, y], i) => near(x, y, 1, i < 2 ? parent.id : undefined))) continue;
      best = { score, room, shape, trail, parent };
    }
    const { room, shape, trail, parent } = best;
    fill(room, shape);
    trail.forEach(([x, y], i) => cells.set(key(x, y), { z: Math.round(parent.z + (room.z - parent.z) * (i + 1) / (trail.length + 1)), room: null }));
    furnish(room, shape, cells, rand);
    placed.push(room);
    rooms.push(room);
  }
  return { cells, rooms, quarters: hall, beds, scenery: landscape(cells) };
}

export const hash = (x, y) => { const n = Math.imul(x * 374761393 + y * 668265263, 1274126177); return (n ^ (n >>> 16)) >>> 0; };

// Ground one level below the town, two blocks around everything walkable: ponds, trees and clutter. Never walked on.
function landscape(cells) {
  const scenery = new Map();
  const ASSETS = ["tree", "pine", "goldtree", "bush", "flowers", "boulder", "shroom", "pine", "tree", "flowers"];
  for (const k of cells.keys()) {
    const [x, y] = k.split(",").map(Number);
    for (let i = -2; i <= 2; i++) for (let j = -2; j <= 2; j++) {
      const a = x + i, b = y + j;
      if (Math.abs(i) + Math.abs(j) > 3 || cells.has(key(a, b)) || scenery.has(key(a, b))) continue;
      const water = hash(Math.floor(a / 4), Math.floor(b / 4)) % 10 < 3, n = hash(a, b);
      // anything tall right in front of a floor would hide it
      const hides = [1, 2, 3].some((s) => cells.has(key(a - s, b - s)) || cells.has(key(a - s + 1, b - s)) || cells.has(key(a - s, b - s + 1)));
      const onTrail = [[1, 0], [-1, 0], [0, 1], [0, -1]].some(([c, d]) => cells.get(key(a + c, b + d))?.room === null);
      let asset = null;
      if (!water && onTrail && n % 5 === 0) asset = "lamppost";
      else if (!water && n % 97 === 1) asset = "well";
      else if (!water && n % 100 < 38) asset = ASSETS[(n >>> 8) % ASSETS.length];
      if (hides && !["flowers", "shroom", "bush"].includes(asset)) asset = null;
      scenery.set(key(a, b), { water, asset });
    }
  }
  return scenery;
}

// Desk beside the middle, the job's furniture round the edges (slots t0.. are tallest first, so they go at the back),
// clutter in groves and a raised ledge in one corner of built rooms.
function furnish(room, shape, cells, rand) {
  const [cx, cy] = room.spot;
  const free = shape.filter((c) => !c.cross).map((c) => ({ x: room.x + c.dx, y: room.y + c.dy }));
  const place = (spot, prop) => { Object.assign(cells.get(key(spot.x, spot.y)), { blocked: true, prop }); free.splice(free.indexOf(spot), 1); };
  place(free.find((c) => c.x === cx - 1 && c.y === cy - 1) || free[0], "desk");
  // the ring round the work spot stays clear, so others can always walk round whoever stands there
  for (let i = free.length - 1; i >= 0; i--) if (Math.abs(free[i].x - cx) <= 1 && Math.abs(free[i].y - cy) <= 1) free.splice(i, 1);
  free.sort((a, b) => a.x + a.y - b.x - b.y);
  const count = Math.min(6, Math.ceil(free.length * 0.55));
  for (let i = 0; i < count && free.length; i++) place(free[i < 3 ? 0 : Math.floor(rand() * free.length)], `t${i}`);
  if (room.cave) for (const prop of ["crystal", "rock", "crystal"]) if (free.length) place(free[Math.floor(rand() * free.length)], prop);
  if (!room.cave) for (const c of shape) {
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
