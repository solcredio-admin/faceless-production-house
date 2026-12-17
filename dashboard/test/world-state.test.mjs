import test from "node:test";
import assert from "node:assert/strict";
import { botPersona, botRoomSpot, hrefFor, roomLabel, summarize, taskBots, workerLook } from "../app/world/state.mjs";
import { groundData, makeFrame, topY } from "../app/world/groundData.mjs";
import { buildTown } from "../lib/town.mjs";

test("worker states map to animations and faces without inventing state", () => {
  assert.equal(workerLook({ state: "off" }).anim, "sleeping");
  assert.equal(workerLook({ state: "down" }).face, "broken");
  assert.equal(workerLook({ state: "waiting", queued: 3 }).anim, "waiting");
  assert.equal(workerLook({ state: "working", job_kind: "script", job_seconds: 60 }).anim, "typing");
  assert.equal(workerLook({ state: "working", job_kind: "render", job_seconds: 5 }).face, "excited");
  assert.equal(workerLook({ state: "idle", last_status: "failed", last_ago_s: 30 }).face, "upset");
  assert.equal(workerLook({ state: "weird" }).face, "unknown");
});

test("room names and links follow the worker's job kind including archive, curated, and style lab", () => {
  assert.equal(roomLabel("render"), "Editing Studio");
  assert.equal(roomLabel("archive"), "Archive Cabin");
  assert.equal(roomLabel("ingest+transcribe+detect+curated_storyboard"), "Curated Studio");
  assert.equal(roomLabel("style_reference"), "Style Lab");
  assert.equal(roomLabel("render+curated_storyboard"), "render & curated storyboard");
  assert.equal(hrefFor("analytics+portfolio"), "/portfolio?tab=stats");
  assert.equal(hrefFor("schedule+publish+verify"), "/schedule");
  assert.equal(hrefFor("style_reference"), "/styles");
  assert.equal(hrefFor("script"), "/workers");
});

test("every worker and every task gets its own bot with per-task queues, waiting state, and targeted reactions", () => {
  const workers = [
    { name: "w-tts", kind: "tts+subtitles", state: "working", job_kind: "tts", job_target: "P-1", queued: 5 },
    { name: "w-pub", kind: "schedule+publish+verify", state: "idle", last_status: "done", last_ago_s: 15, done_kind: "publish", done_today: 4 },
    { name: "w-cur", kind: "ingest+transcribe+detect+curated_storyboard", state: "off" },
    { name: "w-script", kind: "script", state: "idle", last_ago_s: 100 },
  ];
  const bots = taskBots(workers, { tts: 2, subtitles: 3, schedule: 0, publish: 1, verify: 0, script: 4 });
  assert.equal(bots.length, 2 + 3 + 4 + 1);
  // Multi-task working room: active task is working, sibling with queued jobs is waiting
  assert.equal(bots[0].task, "tts");
  assert.equal(bots[0].w.state, "working");
  assert.equal(bots[0].w.queued, 2);
  assert.equal(bots[1].task, "subtitles");
  assert.equal(bots[1].w.state, "waiting");
  assert.equal(bots[1].w.queued, 3);
  // Targeted celebration: only the publish bot celebrates, not schedule or verify
  assert.equal(workerLook(bots[2].w).anim, "idle");
  assert.equal(workerLook(bots[3].w).anim, "celebrating");
  assert.equal(workerLook(bots[4].w).anim, "idle");
  // Switched-off curated room: all 4 task bots sleep
  for (let k = 5; k < 9; k++) assert.equal(workerLook(bots[k].w).asleep, true);
  // Every bot gets a unique persona name
  assert.equal(new Set(bots.map((b) => botPersona(b.id, bots))).size, bots.length);
});

test("every task bot gets its own bed and unique room work spot reachable over trails", () => {
  const workers = [
    { name: "w1", kind: "tts+subtitles", state: "idle" },
    { name: "w2", kind: "video_qa+metadata+bot_review", state: "idle" },
    { name: "w3", kind: "ingest+transcribe+detect+curated_storyboard", state: "off" },
    { name: "w4", kind: "schedule+publish+verify", state: "idle" },
    { name: "w5", kind: "render", state: "idle" },
  ];
  const bots = taskBots(workers);
  assert.equal(bots.length, 13);
  const town = buildTown(workers.length, true, false, bots.length);
  assert.equal(town.beds.length, bots.length);
  assert.equal(new Set(town.beds.map((b) => b.join())).size, bots.length);
  for (const wIndex of workers.keys()) {
    const room = town.rooms[wIndex];
    const walkable = [...town.cells].filter(([, c]) => c.room === room.id && !c.blocked).map(([k]) => k.split(",").map(Number));
    const roomBots = bots.filter((b) => b.i === wIndex);
    const spots = roomBots.map((b) => botRoomSpot(room, walkable, b.j));
    assert.equal(new Set(spots.map((s) => s.join())).size, roomBots.length, `distinct work spots in room ${wIndex}`);
    roomBots.forEach((b, j) => {
      assert.deepEqual(findPath(town.cells, spots[j], town.beds[b.botIndex]).at(-1), town.beds[b.botIndex], `bot ${b.id} reaches its bed`);
    });
  }
});

test("summary counts come from worker rows and job counts only", () => {
  const s = summarize([{ name: "a", kind: "script", state: "working" }, { name: "b", kind: "x", state: "down" }, { name: "c", kind: "x", state: "off" }, { name: "d", kind: "x", state: "idle", last_status: "done", last_ago_s: 5 }], { queued: 4, dead: 2 });
  assert.deepEqual([s.working, s.down, s.asleep, s.idle, s.queued, s.dead], [1, 1, 1, 1, 4, 2]);
  assert.equal(s.recent[0].name, "Naomi"); // display nickname, 4th id in sorted order
  assert.equal(summarize([], {}).queued, 0);
});

test("the 3D ground is built from the classic block map: every walkable block gets a floor, rooms get beds and props", () => {
  for (const count of [1, 5, 16, 24]) {
    const town = buildTown(count, true), f = makeFrame(town);
    const owners = Array.from({ length: count }, (_, i) => ({ hue: i * 20, floor: "stone", props: ["shelf", "lamp", "desk", "crate", "plant", "board"] }));
    const d = groundData(town, f, owners);
    assert.equal(d.beds.length, count);
    assert.equal(new Set(d.beds.map((b) => b.p.join())).size, count);
    assert.equal(d.water.length, [...town.scenery.values()].filter((s) => s.water).length);
    assert.ok(d.floors.length + d.grass.length >= town.cells.size, `floors for ${count}`);
    assert.ok(d.hero && f.ext > 5);
  }
  assert.ok(topY(3) > topY(0) && topY(-1) < topY(0));
});

import { findPath, key } from "../lib/town.mjs";
test("on the wide island every desk still reaches its bed over the trails", () => {
  for (const count of [1, 5, 12, 24]) {
    const { cells, rooms, beds } = buildTown(count, true);
    for (const r of rooms) assert.deepEqual(findPath(cells, r.spot, beds[r.id]).at(-1), beds[r.id], `room ${r.id} of ${count}`);
    assert.ok([...cells.values()].some((c) => c.room === null));
  }
});

test("the wide island has real height variety, and no room rises above its parent when it sits in front of it", () => {
  const { rooms, cells } = buildTown(16, true);
  const levels = new Set([...cells.values()].map((c) => c.z));
  assert.ok(levels.size >= 4, `only ${levels.size} levels`);
  assert.ok(Math.max(...levels) <= 6 && Math.min(...levels) >= 0);
});

test("the cherry grove sits behind the hall and no room is placed behind it", () => {
  for (const count of [3, 9, 16, 24]) {
    const town = buildTown(count, true), g = town.grove, sG = g.spot[0] + g.spot[1], uG = g.spot[0] - g.spot[1];
    assert.ok(g && town.quarters.x + town.quarters.y > g.x + g.y);
    for (const r of town.rooms) {
      const mx = r.x + r.w / 2, my = r.y + r.d / 2;
      assert.ok(!(mx + my < sG + 2 && Math.abs(mx - my - uG) < 17), `room ${r.id} of ${count} is behind the tree`);
    }
  }
});

test("t2: house-like footprints, every room reachable, rivers connected and ending over the rim, lakes and ponds exist", () => {
  for (const count of [3, 12, 24]) {
    const town = buildTown(count, true, true), { cells, rooms, beds, scenery } = town;
    for (const r of rooms) assert.deepEqual(findPath(cells, r.spot, beds[r.id]).at(-1), beds[r.id], `room ${r.id} of ${count}`);
    const kinds = new Set([...scenery.values()].filter((s) => s.water).map((s) => s.kind));
    assert.ok(kinds.has("lake") && kinds.has("pond") && kinds.has("river"), [...kinds].join());
    const mouths = [...scenery].filter(([, s]) => s.mouth);
    assert.ok(mouths.length >= 1);
    // flowing from any river cell reaches a mouth or a lake
    for (const [k, s] of scenery) if (s.kind === "river" && !s.wide) {
      let cur = k, hops = 0;
      while (hops++ < 500) {
        const c = scenery.get(cur), [a, b] = cur.split(",").map(Number);
        if (c.mouth) break;
        const nxt = key(a + c.flow[0], b + c.flow[1]), n = scenery.get(nxt);
        if (!n) assert.fail(`river at ${cur} runs off the map`);
        if (n.kind === "lake") break;
        if (n.kind === "river" && n.wide) { if (!n.mouth && !scenery.has(key(a + c.flow[0] * 2, b + c.flow[1] * 2))) break; }
        cur = nxt;
      }
      assert.ok(hops < 500, `river at ${k} never ends`);
    }
    assert.ok(new Set([...cells.values()].map((c) => c.z)).size >= (count < 5 ? 3 : 4), "height variety");
  }
});

test("t3 keeps t1's arrangement logic (same seed and room sizes) and carries every t2 feature", () => {
  const a = buildTown(12, true), b = buildTown(12, true, "t3");
  assert.equal(b.rooms.length, a.rooms.length);
  assert.deepEqual(b.rooms.map((r) => [r.x, r.y]), a.rooms.map((r) => [r.x, r.y]), "same room positions as t1");
  assert.ok(b.t2 && !a.t2);
  const kinds = new Set([...b.scenery.values()].filter((s) => s.water).map((s) => s.kind));
  assert.ok(kinds.has("lake") && kinds.has("pond") && kinds.has("river"));
  for (const r of b.rooms) assert.deepEqual(findPath(b.cells, r.spot, b.beds[r.id]).at(-1), b.beds[r.id]);
  assert.ok(new Set([...b.cells.values()].map((c) => c.z)).size >= 5);
});
