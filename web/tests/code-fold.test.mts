// N1 smoke tests: when a code block is folded (run: npm test in web/).
import { test } from "node:test";
import assert from "node:assert/strict";
import { CODE_CLAMP_CHARS, CODE_CLAMP_LINES, foldInfo } from "../src/components/conversation/code-fold.ts";

test("short code is not folded", () => {
  const code = Array.from({ length: CODE_CLAMP_LINES }, (_, i) => `x${i} = ${i}`).join("\n");
  assert.deepEqual(foldInfo(code), { lines: CODE_CLAMP_LINES, long: false });
});

test("one line more than the limit is folded and counts its lines", () => {
  const code = Array.from({ length: CODE_CLAMP_LINES + 1 }, (_, i) => `x${i}`).join("\n");
  assert.deepEqual(foldInfo(code), { lines: CODE_CLAMP_LINES + 1, long: true });
});

test("a few very long lines are folded even when the line count is small", () => {
  const code = "print('" + "a".repeat(CODE_CLAMP_CHARS) + "')";
  assert.equal(foldInfo(code).long, true);
});

test("Windows line endings count as lines, not as extra lines", () => {
  const code = Array.from({ length: 5 }, (_, i) => `y${i}`).join("\r\n");
  assert.deepEqual(foldInfo(code), { lines: 5, long: false });
});

test("an empty block is one line and not folded", () => {
  assert.deepEqual(foldInfo(""), { lines: 1, long: false });
});
