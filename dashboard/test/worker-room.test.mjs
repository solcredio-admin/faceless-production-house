import { test } from "node:test";
import assert from "node:assert/strict";
import { QUARTERS_IDLE_SECONDS, shouldReturnToQuarters } from "../lib/worker-room.mjs";

test("idle bots stay in their workroom until 15 minutes after their last job", () => {
  assert.equal(shouldReturnToQuarters({ state: "idle", last_ago_s: 0 }), false);
  assert.equal(shouldReturnToQuarters({ state: "idle", last_ago_s: QUARTERS_IDLE_SECONDS - 1 }), false);
  assert.equal(shouldReturnToQuarters({ state: "idle", last_ago_s: QUARTERS_IDLE_SECONDS }), true);
});

test("a switched-off bot goes to bed right away", () => {
  assert.equal(shouldReturnToQuarters({ state: "off", last_ago_s: 5 }), true);
  assert.equal(shouldReturnToQuarters({ state: "off", last_ago_s: null }), true);
});

test("active, down, and never-completed bots do not enter the sleeping quarters", () => {
  assert.equal(shouldReturnToQuarters({ state: "working", last_ago_s: QUARTERS_IDLE_SECONDS * 2 }), false);
  assert.equal(shouldReturnToQuarters({ state: "down", last_ago_s: QUARTERS_IDLE_SECONDS * 2 }), false);
  assert.equal(shouldReturnToQuarters({ state: "idle", last_ago_s: null }), false);
});
