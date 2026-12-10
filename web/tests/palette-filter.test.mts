// U7 smoke tests for the command palette's search (run: npm test in web/).
import { test } from "node:test";
import assert from "node:assert/strict";
import { filterPalette } from "../src/components/shell/palette-filter.ts";

const items = [
  { id: "new", label: "New task", hint: "Ctrl N", keywords: "start chat" },
  { id: "settings", label: "Open settings" },
  { id: "proj-imm", label: "Switch to project: Immunology", hint: "Project" },
  { id: "conv-tp53", label: "TP53 mutation spectrum", hint: "Immunology", keywords: "tp53 cancer" },
  { id: "review", label: "Review the current task" },
];

test("an empty query returns everything, in order", () => {
  assert.deepEqual(filterPalette(items, "").map((i) => i.id), items.map((i) => i.id));
  assert.deepEqual(filterPalette(items, "   ").length, items.length);
});

test("every word must match somewhere in the label, hint or keywords", () => {
  assert.deepEqual(filterPalette(items, "tp53").map((i) => i.id), ["conv-tp53"]);
  assert.deepEqual(filterPalette(items, "tp53 immunology").map((i) => i.id), ["conv-tp53"]);
  assert.deepEqual(filterPalette(items, "tp53 settings"), []);
});

test("keywords and hints are searched", () => {
  assert.deepEqual(filterPalette(items, "start").map((i) => i.id), ["new"]);
  assert.deepEqual(filterPalette(items, "project").map((i) => i.id), ["proj-imm"]);
});

test("items starting with the first word rank first", () => {
  const out = filterPalette(items, "switch project").map((i) => i.id);
  assert.deepEqual(out, ["proj-imm"]);
  const ranked = filterPalette([{ id: "x", label: "Show the task" }, { id: "y", label: "Review task" }, { id: "z", label: "task list" }], "task").map((i) => i.id);
  assert.deepEqual(ranked, ["z", "x", "y"]);
});

test("the result is capped", () => {
  const many = Array.from({ length: 100 }, (_, n) => ({ id: `n${n}`, label: `Conversation ${n}` }));
  assert.equal(filterPalette(many, "conversation", 10).length, 10);
});
