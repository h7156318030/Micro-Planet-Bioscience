// The banner shows only real failures (run: npm test in web/).
import { test } from "node:test";
import assert from "node:assert/strict";
import { firstFailure } from "../src/lib/setup-check.ts";

test("the first failure is returned, warnings are skipped", () => {
  const checks = [
    { label: "Python packages", status: "warn", detail: "squidpy missing" },
    { label: "Model", status: "fail", detail: "No model", fix: "Add one" },
    { label: "Agent", status: "fail", detail: "Crashed" },
  ];
  assert.equal(firstFailure(checks)?.label, "Model");
});

test("no failures means no banner", () => {
  assert.equal(firstFailure([{ label: "R", status: "warn", detail: "none" }]), null);
  assert.equal(firstFailure([]), null);
});
