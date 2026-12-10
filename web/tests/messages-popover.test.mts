// The messages list on the home and in the sidebar (run: npm test in web/).
import { test } from "node:test";
import assert from "node:assert/strict";
import { messageRows } from "../src/lib/unread.ts";

const row = (id: string, updated: number, extra: { unread?: number; archived?: number } = {}) => ({ id, updated, ...extra });

test("sessions with a new answer come first, then the rest, newest first", () => {
  const rows = [row("a", 1), row("b", 5, { unread: 1 }), row("c", 9), row("d", 7, { unread: 1 })];
  assert.deepEqual(messageRows(rows).map((r) => r.id), ["d", "b", "c", "a"]);
});

test("archived sessions are left out and the list is capped", () => {
  const rows = [row("old", 1, { archived: 1 }), ...Array.from({ length: 10 }, (_, i) => row(`s${i}`, i))];
  const shown = messageRows(rows, 3);
  assert.equal(shown.length, 3);
  assert.equal(shown.some((r) => r.id === "old"), false);
  assert.deepEqual(shown.map((r) => r.id), ["s9", "s8", "s7"]);
});

test("an empty list gives an empty list", () => {
  assert.deepEqual(messageRows([]), []);
});
