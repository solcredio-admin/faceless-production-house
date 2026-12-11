import { test } from "node:test";
import assert from "node:assert/strict";
import { buildTown, findPath, key } from "../lib/town.mjs";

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
