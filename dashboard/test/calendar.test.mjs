import test from "node:test";
import assert from "node:assert/strict";
import { channelColor, dateKeyInZone, groupByDate, monthGrid, timeInZone, weekGrid } from "../lib/calendar.mjs";

test("monthGrid builds complete Sunday-first calendar grids with accurate today marker", () => {
  const dec = monthGrid(2026, 11, "2026-12-17"); // Dec 2026
  assert.ok(dec.length === 35 || dec.length === 42);
  assert.equal(dec.filter((c) => c.inMonth).length, 31);
  assert.equal(dec.filter((c) => c.isToday).length, 1);
  assert.equal(dec.find((c) => c.isToday).dateKey, "2026-12-17");
});

test("weekGrid returns 7 consecutive days starting on Sunday", () => {
  const wk = weekGrid("2026-12-17", "2026-12-17"); // Thursday
  assert.equal(wk.length, 7);
  assert.equal(wk[0].dateKey, "2026-12-13");
  assert.equal(wk[6].dateKey, "2026-12-19");
  assert.equal(wk.find((c) => c.isToday).dateKey, "2026-12-17");
});

test("dateKeyInZone, timeInZone, and groupByDate respect Asia/Manila timezone", () => {
  // 2026-12-17T16:30:00Z is 2026-12-18 00:30 in Asia/Manila (UTC+8)
  assert.equal(dateKeyInZone("2026-12-17T16:30:00Z", "Asia/Manila"), "2026-12-18");
  assert.equal(timeInZone("2026-12-17T16:30:00Z", "Asia/Manila"), "00:30");

  const grouped = groupByDate([
    { publication_id: 2, scheduled_for: "2026-12-18T10:00:00+08:00" },
    { publication_id: 1, scheduled_for: "2026-12-18T09:00:00+08:00" },
    { publication_id: 3, published_at: "2026-12-17T16:30:00Z" },
  ], "Asia/Manila");
  assert.equal(grouped.size, 1);
  assert.deepEqual(grouped.get("2026-12-18").map((p) => p.publication_id), [3, 1, 2]);
});

test("channelColor assigns distinct colors for CH01..CH06", () => {
  const colors = ["CH01", "CH02", "CH03", "CH04", "CH05", "CH06"].map(channelColor);
  assert.equal(new Set(colors).size, 6);
});
