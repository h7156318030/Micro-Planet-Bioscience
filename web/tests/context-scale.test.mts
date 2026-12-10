// The context panel scales its local count to the input the service reported. Run: npm test in web/.
import { test } from "node:test";
import assert from "node:assert/strict";
import { onReportedScale } from "../src/lib/context-scale.ts";

// the latest call of a real conversation: 19,462 input tokens reported, the local parts and the full history counted here
const parts = { system: 6404, tools: 5564, messages: 3452, tool_calls: 486, tool_results: 7995, full_history: 25417, tokenizer: "o200k_base" };

test("the parts of a call add up to the input the service reported", () => {
  const { k, counted } = onReportedScale(parts as never, 19462);
  assert.equal(counted, 23901);
  assert.ok(Math.abs(counted * k - 19462) < 1e-6);
});

test("the full history on the same scale is about 21k, not 25k", () => {
  const { k } = onReportedScale(parts as never, 19462);
  assert.equal(Math.round((parts.full_history * k) / 1000), 21);
});

test("with no parts counted, nothing is scaled", () => {
  const empty = { ...parts, system: 0, tools: 0, messages: 0, tool_calls: 0, tool_results: 0 };
  const { k, counted } = onReportedScale(empty as never, 500);
  assert.equal(counted, 0);
  assert.equal(k, 1);
});
