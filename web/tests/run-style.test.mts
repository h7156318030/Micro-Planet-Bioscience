import assert from "node:assert/strict";
import { test } from "node:test";
import { ONCE, intervalLabel, styleRequest } from "../src/lib/run-style.ts";

test("a plain message sets no goal and no loop", () => {
  assert.equal(styleRequest(ONCE, "c1", "do it"), null);
});

test("a goal carries its round cap, a loop its interval and count", () => {
  assert.deepEqual(styleRequest({ ...ONCE, kind: "goal", rounds: 3 }, "c1", "find 3 papers"), { conversation_id: "c1", kind: "goal", text: "find 3 papers", max_rounds: 3 });
  assert.deepEqual(styleRequest({ ...ONCE, kind: "loop", minutes: 30, runs: 5 }, "c1", "check"), { conversation_id: "c1", kind: "loop", text: "check", minutes: 30, max_runs: 5 });
});

test("an interval reads short", () => {
  assert.deepEqual([5, 60, 180, 1440, 90].map(intervalLabel), ["5 min", "1 h", "3 h", "1 d", "90 min"]);
});
