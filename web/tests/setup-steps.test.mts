// The setup wizard's steps (run: npm test in web/).
import { test } from "node:test";
import assert from "node:assert/strict";
import { buildSetupSteps, setupSummary } from "../src/lib/setup-steps.ts";

const all = (status: string) => [
  { id: "model", label: "Model", status, detail: "d", fix: "f" },
  { id: "agent", label: "Agent", status, detail: "d", fix: "" },
  { id: "storage", label: "Data", status, detail: "d", fix: "" },
  { id: "secrets", label: "Keys", status, detail: "d", fix: "" },
  { id: "python", label: "Python", status, detail: "d", fix: "" },
  { id: "r", label: "R", status, detail: "d", fix: "" },
];

test("everything ok means every step is done and Biomni is ready", () => {
  const steps = buildSetupSteps(all("ok"));
  assert.ok(steps.every((s) => s.state === "done"));
  assert.deepEqual(setupSummary(steps), { ready: true, required: 0, optional: 0 });
});

test("a failed required step is still to do and blocks readiness", () => {
  const checks = all("ok").map((c) => (c.id === "model" ? { ...c, status: "fail", detail: "No model", fix: "Add one" } : c));
  const steps = buildSetupSteps(checks);
  assert.equal(steps.find((s) => s.id === "model")?.state, "todo");
  assert.equal(steps.find((s) => s.id === "model")?.fix, "Add one");
  assert.equal(setupSummary(steps).ready, false);
});

test("a warning on an optional step is optional, not a blocker", () => {
  const checks = all("ok").map((c) => (c.id === "r" ? { ...c, status: "warn" } : c));
  const steps = buildSetupSteps(checks);
  assert.equal(steps.find((s) => s.id === "r")?.state, "optional");
  assert.deepEqual(setupSummary(steps), { ready: true, required: 0, optional: 1 });
});

test("a step the check did not report is marked not checked", () => {
  const steps = buildSetupSteps([]);
  assert.equal(steps.find((s) => s.id === "model")?.state, "todo");
  assert.equal(steps.find((s) => s.id === "model")?.detail, "Not checked yet.");
});

test("each step links to the settings page that fixes it", () => {
  for (const s of buildSetupSteps(all("ok"))) assert.match(s.href, /^\/settings\?section=/);
});
