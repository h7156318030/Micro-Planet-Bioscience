// When the first-run setup opens by itself (run: npm test in web/).
import { test } from "node:test";
import assert from "node:assert/strict";
import { setupIsFinished, shouldOpenSetup } from "../src/lib/first-run.ts";
import { buildSetupSteps } from "../src/lib/setup-steps.ts";

const checks = (status: string) => ["model", "agent", "storage", "secrets", "python", "r"].map((id) => ({ id, label: id, status, detail: "d", fix: "" }));
const open = buildSetupSteps(checks("fail"));
const done = buildSetupSteps(checks("ok"));

test("a fresh install with a required step open opens the setup", () => {
  assert.equal(shouldOpenSetup({ finished: false, skipped: false }, open), true);
});

test("once finished, the setup never opens again", () => {
  assert.equal(shouldOpenSetup({ finished: true, skipped: false }, open), false);
});

test("a skipped setup does not reopen by itself", () => {
  assert.equal(shouldOpenSetup({ finished: false, skipped: true }, open), false);
});

test("with every required step done, it does not open", () => {
  assert.equal(shouldOpenSetup({ finished: false, skipped: false }, done), false);
});

test("the setup counts as finished only when every required step is done", () => {
  assert.equal(setupIsFinished(done), true);
  assert.equal(setupIsFinished(open), false);
});
