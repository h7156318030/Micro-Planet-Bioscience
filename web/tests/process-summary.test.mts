// The folded working-steps line: the step count, the seconds and the current step. Run: npm test in web/.
import { test } from "node:test";
import assert from "node:assert/strict";
import { codeTitle, inferActivityPhase, processSummary } from "../src/lib/process-summary.ts";

const code = (c: string, elapsed?: number) => ({ type: "code", language: "python", code: c, elapsed, seq: 0, ts: 0 });
const obs = (elapsed: number) => ({ type: "observation", text: "ok", files: [], elapsed, seq: 0, ts: 0 });

test("the title is the first comment of a code step, and a code step without one has none", () => {
  assert.equal(codeTitle("# Query TP53 variants\nprint(1)"), "Query TP53 variants");
  assert.equal(codeTitle("import pandas as pd"), "");
  assert.equal(codeTitle("# -*- coding: utf-8 -*-"), "");
});

test("the summary counts the steps and their seconds, and names the latest step", () => {
  const items = [code("# Check the settings page", 0.5), obs(0.5), code("# Read the CV", 2), obs(2), code("# Save the profile", 1)];
  const s = processSummary(items as never);
  assert.equal(s.steps, 3);
  assert.equal(s.secs, 6); // the code and the output of each step, as the folded line always counted them
  assert.equal(s.current, "Save the profile");
});

test("a run with no code step has no current step", () => {
  const s = processSummary([{ type: "reasoning", text: "thinking", seq: 0, ts: 0 }] as never);
  assert.equal(s.steps, 0);
  assert.equal(s.current, "");
});

test("inferActivityPhase distinguishes thinking, searching, plotting, executing, and done", () => {
  assert.equal(inferActivityPhase([code("# x", 1)] as never, false), "done");
  assert.equal(inferActivityPhase([{ type: "reasoning", text: "hmm", seq: 1, ts: 0 }] as never, true), "thinking");
  assert.equal(inferActivityPhase([code("# search\npubmed_search('TP53')", 0)] as never, true), "searching");
  assert.equal(inferActivityPhase([code("# plot\nimport matplotlib.pyplot as plt", 0)] as never, true), "plotting");
  assert.equal(inferActivityPhase([code("# calc\nx = 1 + 1", 0)] as never, true), "executing");
  assert.equal(inferActivityPhase([code("# search\npubmed_search('TP53')", 0), obs(1.2)] as never, true), "thinking");
});

