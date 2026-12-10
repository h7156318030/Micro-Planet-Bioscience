// What the classification page says about the service and its recorded decisions (run: npm test in web/).
import { test } from "node:test";
import assert from "node:assert/strict";
import { describeRow, sourceText, statusOf } from "../src/lib/classification.ts";

const state = (over: Record<string, unknown> = {}) => ({ active: true, key_saved: true, key_from_env: false, enabled: true, stats: { paused_seconds: 0 }, ...over });

test("no key means it needs one, whatever else is set", () => {
  assert.equal(statusOf(state({ key_saved: false, active: false })), "needs-key");
  assert.equal(statusOf(state({ key_saved: false, key_from_env: true })), "active");
});

test("switched off, paused and active are told apart", () => {
  assert.equal(statusOf(state({ enabled: false, active: false })), "off");
  assert.equal(statusOf(state({ stats: { paused_seconds: 40 } })), "paused");
  assert.equal(statusOf(state()), "active");
});

test("a decision row says who decided, and a source that is not known reads as the rules", () => {
  assert.deepEqual(describeRow({ ts: 1, purpose: "route", decision: "direct", source: "jev" }), { kind: "decision", title: "direct", detail: "The service decided" });
  assert.equal(sourceText("rules-after-failure"), "The service failed, the rules decided");
  assert.equal(sourceText("something-new"), "The rules decided");
  assert.equal(sourceText(undefined), "The rules decided");
});

test("a call row shows its time and its numbers, a failed one its error", () => {
  const row = { ts: 1, purpose: "route", ok: true, ms: 312, answers: { lane: { choice: "direct", p: 0.93 }, fresh: 0.04 } };
  assert.deepEqual(describeRow(row), { kind: "call", title: "route", detail: "312 ms · lane: direct 0.93 · fresh 0.04" });
  assert.deepEqual(describeRow({ ts: 1, purpose: "select", ok: false, error: "HTTP 401" }), { kind: "failure", title: "select", detail: "HTTP 401" });
});
