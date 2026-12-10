// The records of the code risk review. Run: npm test in web/.
import { test } from "node:test";
import assert from "node:assert/strict";
import { counts, filtered, firstFinding, outcomeOf, verdictNote } from "../src/lib/review-log.ts";

const e = (verdict: string, findings: { kind: string; line: number; detail: string }[] = []) => ({ ts: 1, verdict, findings, code: "" });

test("a verdict becomes what happened to the step", () => {
  assert.equal(outcomeOf("allow"), "allowed");
  assert.equal(outcomeOf("allow (full tier)"), "allowed");
  assert.equal(outcomeOf("refused"), "refused");
  assert.equal(outcomeOf("refused (network allowlist)"), "refused");
  assert.equal(outcomeOf("deny"), "declined");
  assert.equal(outcomeOf(""), "declined");
});

test("the reason in brackets is kept apart", () => {
  assert.equal(verdictNote("allow (full tier)"), "full tier");
  assert.equal(verdictNote("allow"), "");
});

test("the first finding is shown with its line", () => {
  assert.equal(firstFinding(e("allow", [{ kind: "delete", line: 3, detail: "removes a file" }])), "line 3: removes a file");
  assert.equal(firstFinding(e("allow", [{ kind: "delete", line: 0, detail: "x" }])), "x");
  assert.equal(firstFinding(e("refused (network allowlist)")), "");
});

test("counts and filters agree", () => {
  const list = [e("allow"), e("allow (full tier)"), e("refused"), e("deny")];
  assert.deepEqual(counts(list), { allowed: 2, refused: 1, declined: 1 });
  assert.equal(filtered(list, "allowed").length, 2);
  assert.equal(filtered(list, "all").length, 4);
});
