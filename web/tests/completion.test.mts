// The line under a finished answer: time, files and code runs (run: npm test in web/).
import { test } from "node:test";
import assert from "node:assert/strict";
import { completionOf, completionText } from "../src/lib/completion.ts";

const labels = { took: (s: string) => `took ${s}`, files: (n: number) => `${n} files`, runs: (n: number) => `${n} code runs` };

test("time runs from the first event to the done event", () => {
  const c = completionOf([{ type: "plan", ts: 100 }, { type: "code", ts: 110 }, { type: "done", ts: 193 }]);
  assert.equal(c.seconds, 93);
});

test("an unfinished task has no time", () => {
  assert.equal(completionOf([{ type: "plan", ts: 100 }]).seconds, null);
});

test("files are counted once even when the same file is listed twice", () => {
  const c = completionOf([
    { type: "observation", artifacts: [{ path: "a.png" }, { path: "report.docx" }] },
    { type: "observation", artifacts: [{ path: "a.png" }] },
  ]);
  assert.equal(c.artifacts, 2);
});

test("code runs are the code events", () => {
  assert.equal(completionOf([{ type: "code" }, { type: "tool" }, { type: "code" }]).codeRuns, 2);
});

test("the line leaves out empty parts and joins the rest", () => {
  const text = completionText({ seconds: 93, artifacts: 2, codeRuns: 0 }, labels);
  assert.equal(text, "took 1m 33s · 2 files");
  assert.equal(completionText({ seconds: null, artifacts: 0, codeRuns: 0 }, labels), "");
});
