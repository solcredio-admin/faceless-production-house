// Guards the hand-edited progress file: a typo here would break the build or show wrong numbers.
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

const data = JSON.parse(readFileSync(new URL("../data/progress.json", import.meta.url)));
const OK = new Set(["done", "doing", "todo", "blocked"]);

test("phases are numbered 1..n and currentPhase exists", () => {
  data.phases.forEach((p, i) => assert.equal(p.id, i + 1));
  assert.ok(data.phases.some((p) => p.id === data.currentPhase));
});

test("every task and decision has a known status", () => {
  for (const t of [...data.phases.flatMap((p) => p.tasks), ...data.decisions]) {
    assert.ok(OK.has(t.status), `bad status "${t.status}" on "${t.title}"`);
  }
  for (const [id, s] of Object.entries(data.workflowStatus)) assert.ok(OK.has(s), `${id}: ${s}`);
});

test("criteriaMet indexes point at real criteria", () => {
  for (const i of data.criteriaMet) assert.ok(i >= 1 && i <= data.criteria.length);
});
