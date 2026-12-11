import { test } from "node:test";
import assert from "node:assert/strict";
import { buildTown, findPath, key, stepBots } from "../lib/town.mjs";

test("every bot can hop from its desk to its bed and back, one block and one level at a time", () => {
  for (const count of [1, 2, 5, 7, 16, 23, 40]) {
    const { cells, rooms, beds } = buildTown(count);
    assert.equal(new Set(beds.map(String)).size, count);
    for (const room of rooms) {
      for (const [from, to] of [[room.spot, beds[room.id]], [beds[room.id], room.spot]]) {
        const path = findPath(cells, from, to);
        assert.deepEqual(path.at(-1), to, `no route for room ${room.id} of ${count}`);
        let prev = from;
        for (const step of path) {
          assert.equal(Math.abs(step[0] - prev[0]) + Math.abs(step[1] - prev[1]), 1);
          assert.ok(Math.abs(cells.get(key(...step)).z - cells.get(key(...prev)).z) <= 1);
          assert.ok(!cells.get(key(...step)).blocked);
          prev = step;
        }
      }
    }
  }
});

test("scenery surrounds the town without ever covering a walkable block", () => {
  const { cells, scenery } = buildTown(16);
  assert.ok(scenery.size > 0);
  for (const k of scenery.keys()) assert.ok(!cells.has(k));
});

test("bots never share a block, and everyone still gets where they are going", () => {
  for (const count of [2, 9, 16, 23]) {
    const { cells, rooms, beds } = buildTown(count);
    let bots = rooms.map((r, i) => ({ pos: beds[i], target: r.spot }));
    for (const targets of [rooms.map((r) => r.spot), beds, rooms.map((r) => r.spot)]) {
      bots = bots.map((b, i) => ({ ...b, target: targets[i] }));
      let ticks = 0, shared = 0;
      while (bots.some((b) => key(...b.pos) !== key(...b.target))) {
        const next = stepBots(cells, bots);
        next.forEach((b, i) => assert.ok(Math.abs(b.pos[0] - bots[i].pos[0]) + Math.abs(b.pos[1] - bots[i].pos[1]) <= 1));
        shared += next.length - new Set(next.map((b) => key(...b.pos))).size;
        bots = next;
        assert.ok(++ticks < 1500, `stuck with ${count} bots: ${bots.filter((b) => key(...b.pos) !== key(...b.target)).length} never arrived`);
      }
      assert.equal(shared, 0, `${shared} overlaps with ${count} bots`);
    }
  }
});

test("two bots meeting on a one-wide trail pass without walking through each other", () => {
  // a bridge between two 3x3 platforms
  const cells = new Map();
  for (const x0 of [0, 7]) for (let x = 0; x < 3; x++) for (let y = 0; y < 3; y++) cells.set(key(x0 + x, y), { z: 0, room: x0 });
  for (let x = 3; x < 7; x++) cells.set(key(x, 1), { z: 0, room: null });
  let bots = [{ pos: [0, 1], target: [9, 1] }, { pos: [9, 1], target: [0, 1] }];
  for (let tick = 0; tick < 60; tick++) {
    bots = stepBots(cells, bots);
    assert.notEqual(key(...bots[0].pos), key(...bots[1].pos));
  }
  assert.deepEqual(bots.map((b) => b.pos), [[9, 1], [0, 1]]);
});
