// Saved evaluation runs on the Quality tab. Run: npm test in web/.
import { test } from "node:test";
import assert from "node:assert/strict";
import { defaultPair, differentSize, formatDelta, formatMetric, metricLabel, tone, worseMetrics } from "../src/lib/eval-runs.ts";

const run = (name: string, questions = 1) => ({ name, saved_at: 1, summary: {}, questions });

test("rates are shown as percentages and counts as numbers", () => {
  assert.equal(formatMetric("facts_rate", 0.967), "96.7%");
  assert.equal(formatMetric("finished", 34), "34");
  assert.equal(formatMetric("facts_rate", null), "—");
  assert.equal(formatMetric("facts_rate", undefined), "—");
});

test("a change carries its sign", () => {
  assert.equal(formatDelta("facts_rate", -0.05), "−5%");
  assert.equal(formatDelta("ungrounded_total", 3), "+3");
  assert.equal(formatDelta("finished", 0), "0");
});

test("the newest run is set against the one before it", () => {
  assert.deepEqual(defaultPair([run("c"), run("b"), run("a")]), { before: "b", after: "c" });
  assert.equal(defaultPair([run("a")]), null);
  assert.equal(defaultPair([]), null);
});

test("the earlier run is one that asked as many questions, when there is one", () => {
  const runs = [run("new", 34), run("small", 1), run("old", 34)];
  assert.deepEqual(defaultPair(runs), { before: "old", after: "new" });
  assert.deepEqual(defaultPair([run("new", 34), run("small", 1)]), { before: "small", after: "new" });
  assert.equal(differentSize(runs, "small", "new"), true);
  assert.equal(differentSize(runs, "old", "new"), false);
  assert.equal(differentSize(runs, "gone", "new"), false);
});

test("metrics have names, and an unknown one keeps its own", () => {
  assert.equal(metricLabel("facts_rate"), "Expected facts found");
  assert.equal(metricLabel("brand_new"), "brand_new");
});

test("worse is a warning", () => {
  assert.equal(tone("worse"), "warn");
  assert.equal(tone("better"), "good");
  assert.equal(tone("same"), "plain");
  const m = [
    { metric: "a", before: 1, after: 0, delta: -1, verdict: "worse" as const },
    { metric: "b", before: 1, after: 1, delta: 0, verdict: "same" as const },
  ];
  assert.deepEqual(worseMetrics(m).map((x) => x.metric), ["a"]);
});
