// What restoring the default permissions says it did. Run: npm test in web/.
import { test } from "node:test";
import assert from "node:assert/strict";
import { restoreLines } from "../src/lib/restore-summary.ts";

const label = (n: string) => n.toUpperCase();

test("filling in what is missing says what was added and what was kept", () => {
  const lines = restoreLines({ overwrite: false, added: ["digest"], kept: ["files"], reset: [] }, label);
  assert.deepEqual(lines, [
    { key: "Filled in with the default: {list}", list: ["DIGEST"] },
    { key: "Your own choices were kept: {list}", list: ["FILES"] },
  ]);
});

test("when nothing was missing and nothing differs, it says so", () => {
  const lines = restoreLines({ overwrite: false, added: [], kept: [], reset: [] });
  assert.equal(lines.length, 1);
  assert.match(lines[0].key, /Nothing was missing/);
});

test("only kept choices: no 'filled in' line", () => {
  const lines = restoreLines({ overwrite: false, added: [], kept: ["files", "note"], reset: [] });
  assert.deepEqual(lines, [{ key: "Your own choices were kept: {list}", list: ["files", "note"] }]);
});

test("a full reset lists what went back to its default", () => {
  assert.deepEqual(restoreLines({ overwrite: true, added: [], kept: [], reset: ["files"] }, label), [{ key: "Back to the default: {list}", list: ["FILES"] }]);
});

test("a full reset with nothing to change says every action already had its default", () => {
  const lines = restoreLines({ overwrite: true, added: [], kept: [], reset: [] });
  assert.deepEqual(lines, [{ key: "Every action already had its default.", list: [] }]);
});
