// The app's own reminders are not shown; real notices are (run: npm test in web/).
import { test } from "node:test";
import assert from "node:assert/strict";
import { isReminder } from "../src/lib/workspace.ts";

test("task sizes, reminders to the model and a plan check with nothing open are hidden", () => {
  for (const e of [
    { type: "notice", kind: "tier", text: "Medium task: x" },
    { type: "notice", text: "Complex task: the agent writes a detailed plan" },
    { type: "notice", kind: "routing", text: "Routed by the classification service: standard." },
    { type: "notice", text: "The judge thinks the material may already be enough; more." },
    { type: "notice", text: "3 rounds of tool work so far: reminded" },
    { type: "notice", kind: "internal", text: "anything" },
    { type: "notice", kind: "plan_check", text: "x", plan_check: { open: [] } },
  ]) assert.equal(isReminder(e), true, e.text);
});

test("what the reader needs stays", () => {
  for (const e of [
    { type: "notice", text: "gpt-6-luna: out of quota. This task continues with gpt-6.1-terra." },
    { type: "notice", text: "The time budget for this step (7 min) is used up." },
    { type: "notice", kind: "plan_check", text: "x", plan_check: { open: ["step 2"] } },
    { type: "answer", text: "Complex task: an answer" },
  ]) assert.equal(isReminder(e), false, e.text);
});
