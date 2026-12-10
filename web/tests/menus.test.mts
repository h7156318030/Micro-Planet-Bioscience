// The top menu bar's model (run: npm test in web/).
import { test } from "node:test";
import assert from "node:assert/strict";
import { stepItem, visibleEntries, visibleMenus, type MenuEntry } from "../src/lib/menus.ts";

const item = (id: string, extra: { hidden?: boolean; disabled?: boolean } = {}): MenuEntry => ({ id, label: id, ...extra });

test("hidden items are dropped and separators never lead, trail or double up", () => {
  const out = visibleEntries(["sep", item("a"), "sep", item("b", { hidden: true }), "sep", item("c"), "sep"]);
  assert.deepEqual(out.map((e) => (e === "sep" ? "-" : e.id)), ["a", "-", "c"]);
});

test("a separator between two hidden groups collapses", () => {
  const out = visibleEntries([item("a"), "sep", item("b", { hidden: true }), "sep", item("c")]);
  assert.deepEqual(out.map((e) => (e === "sep" ? "-" : e.id)), ["a", "-", "c"]);
});

test("a menu with nothing left to show is dropped", () => {
  const menus = visibleMenus([
    { id: "file", label: "File", items: [item("new")] },
    { id: "session", label: "Session", items: [item("move", { hidden: true }), "sep"] },
  ]);
  assert.deepEqual(menus.map((m) => m.id), ["file"]);
});

test("the arrow keys skip separators and disabled items, and wrap around", () => {
  const items: MenuEntry[] = [item("a"), "sep", item("b", { disabled: true }), item("c")];
  assert.equal(stepItem(items, 0, 1), 3);
  assert.equal(stepItem(items, 3, 1), 0);
  assert.equal(stepItem(items, 0, -1), 3);
  assert.equal(stepItem([item("x", { disabled: true })], 0, 1), -1);
});
