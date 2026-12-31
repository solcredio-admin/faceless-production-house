import { test } from "node:test";
import assert from "node:assert/strict";
import { byProvider, clock, productionStatus, week } from "../lib/usage.mjs";

const now = new Date(2026, 11, 31, 18, 0);
const at = (...a) => new Date(...a).toISOString();
const lane = (id, open, why) => ({ id, name: id, open, why });

test("reset times name the day only when it is not today", () => {
  assert.equal(clock(at(2026, 11, 31, 21, 53), now), "9:53 PM");
  assert.equal(clock(at(2027, 0, 2, 9, 5), now), "Sat 9:05 AM");
  assert.equal(clock(at(2027, 0, 7, 18, 30), now), "Jan 7, 6:30 PM");
  assert.equal(clock(null, now), null);
});

test("the status line says what runs, or why it is paused and until when", () => {
  const paused = { open: false, retry_at: at(2026, 11, 31, 21, 53), lanes: [lane("agy-gemini", false, "weekly pace"), lane("claude", false, "5h limit")] };
  assert.equal(productionStatus({ open: true, lanes: [lane("agy-gemini", false, "cooldown"), lane("claude", true, "ok")] }).text, "Production running on Claude");
  assert.equal(productionStatus(paused, true, now).text, "Paused until 9:53 PM: limits used up");
  assert.equal(productionStatus({ open: false, retry_at: null, lanes: [] }).text, "Paused: no subscription available");
  assert.equal(productionStatus({ open: true, lanes: [lane("agy-gemini", true, "ok")] }, false).state, "paused");
  assert.equal(productionStatus(null).state, "unknown");
});

test("raw providers with the same name are added together", () => {
  assert.deepEqual(byProvider([
    { provider: "http://llm:8080/v1", input_tokens: 1, output_tokens: 2 }, { provider: "local", input_tokens: 4, output_tokens: null },
    { provider: "agy-cli", input_tokens: 5, output_tokens: 5 }]), { "Local model": 7, Agy: 10 });
});

test("the week always has 7 days, across a year end, and follows the server's day when it is ahead", () => {
  const days = week([{ day: "2027-01-01", provider: "agy-cli", tokens: 9 }, { day: "2020-01-01", provider: "agy-cli", tokens: 1 }], "2026-12-31");
  assert.deepEqual([days.length, days[0].day, days[6].day, days[6].total, days[5].total], [7, "2026-12-26", "2027-01-01", 9, 0]);
});
