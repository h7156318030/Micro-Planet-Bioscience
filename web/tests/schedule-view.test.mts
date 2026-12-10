import { test } from "node:test";
import assert from "node:assert/strict";
import { collapseRepeats, groupByDay, healthOf, nextUp, PRESETS, untilText } from "../src/lib/schedule-view.ts";

const job = (over = {}) => ({ enabled: true, next_run: 1000, last_run: null, last_status: "", fail_streak: 0, ...over });
const tr = (key: string, vars: Record<string, string | number> = {}) => key.replace(/\{(\w+)\}/g, (_, k) => String(vars[k]));

test("health: paused wins, then a failed last run, then running, then fine, then not run yet", () => {
  assert.equal(healthOf(job({ enabled: false, last_status: "failed" })), "paused");
  assert.equal(healthOf(job({ last_status: "failed", last_run: 5 })), "failed");
  assert.equal(healthOf(job({ fail_streak: 2, last_run: 5 })), "failed");
  assert.equal(healthOf(job({ last_status: "running" })), "running");
  assert.equal(healthOf(job({ last_run: 5, last_status: "started" })), "ok");
  assert.equal(healthOf(job()), "new");
});

test("the time until a run reads in minutes, hours and days", () => {
  assert.equal(untilText(1030, 1000, tr), "due now");
  assert.equal(untilText(1000 - 500, 1000, tr), "due now");
  assert.equal(untilText(1000 + 600, 1000, tr), "in 10 min");
  assert.equal(untilText(1000 + 7200, 1000, tr), "in 2 h");
  assert.equal(untilText(1000 + 3 * 86400, 1000, tr), "in 3 d");
});

test("the next job is the soonest switched-on one; none when all are paused", () => {
  const a = job({ next_run: 300 });
  const b = job({ next_run: 100 });
  const c = job({ next_run: 50, enabled: false });
  assert.equal(nextUp([a, b, c]), b);
  assert.equal(nextUp([c]), null);
  assert.equal(nextUp([]), null);
});

test("the presets use the server's weekday numbering (Monday is 0)", () => {
  const monday = PRESETS.find((p) => p.id === "monday");
  assert.deepEqual(monday?.weekdays, [0]);
  assert.deepEqual(PRESETS.find((p) => p.id === "weekdays")?.weekdays, [0, 1, 2, 3, 4]);
  assert.equal(new Set(PRESETS.map((p) => p.id)).size, PRESETS.length);
});

test("runs are grouped by calendar day, counted from today", () => {
  const noon = new Date(2026, 10, 21, 12, 0, 0).getTime() / 1000;
  const at = (day: number, hour: number) => new Date(2026, 10, day, hour, 0, 0).getTime() / 1000;
  const groups = groupByDay(
    [
      { job_id: "a", name: "A", at: at(21, 18) },
      { job_id: "a", name: "A", at: at(22, 8) },
      { job_id: "b", name: "B", at: at(22, 9) },
      { job_id: "a", name: "A", at: at(25, 8) },
    ],
    noon,
  );
  assert.deepEqual(groups.map((g) => [g.offset, g.items.length]), [[0, 1], [1, 2], [4, 1]]);
});

test("a job that runs several times in a day is shown once with its count", () => {
  const items = [
    { job_id: "a", name: "A", at: 100 },
    { job_id: "b", name: "B", at: 90 },
    { job_id: "a", name: "A", at: 200 },
    { job_id: "a", name: "A", at: 300 },
  ];
  assert.deepEqual(collapseRepeats(items), [
    { job_id: "b", name: "B", first: 90, count: 1 },
    { job_id: "a", name: "A", first: 100, count: 3 },
  ]);
});
