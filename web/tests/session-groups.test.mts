// The sidebar's session groups (run: npm test in web/).
import { test } from "node:test";
import assert from "node:assert/strict";
import { filterSessions, groupSessions, marker } from "../src/lib/session-groups.ts";

const now = new Date(2026, 10, 21, 15, 0, 0); // 21 Nov 2026, 15:00 local
const at = (daysAgo: number, hour = 9) => new Date(2026, 10, 21 - daysAgo, hour, 0, 0).getTime() / 1000;
const row = (id: string, updated: number, extra: Record<string, unknown> = {}) => ({ id, title: `t-${id}`, updated, ...extra });

test("sessions fall into today, yesterday, the last week and earlier, newest first", () => {
  const groups = groupSessions([row("old", at(30)), row("a", at(0, 8)), row("b", at(0, 14)), row("y", at(1)), row("w", at(5))], now);
  assert.deepEqual(groups.map((g) => [g.key, g.items.map((r) => r.id)]), [
    ["today", ["b", "a"]],
    ["yesterday", ["y"]],
    ["week", ["w"]],
    ["earlier", ["old"]],
  ]);
});

test("pinned sessions come first whatever their age, and archived ones are left out", () => {
  const groups = groupSessions([row("p", at(40), { pinned: 1 }), row("t", at(0)), row("x", at(0), { archived: 1 })], now);
  assert.deepEqual(groups.map((g) => g.key), ["pinned", "today"]);
  assert.deepEqual(groups[1].items.map((r) => r.id), ["t"]);
});

test("a group with nothing in it is not returned", () => {
  assert.deepEqual(groupSessions([], now), []);
  assert.deepEqual(groupSessions([row("a", at(0))], now).map((g) => g.label), ["Today"]);
});

test("the marker is running, error or unread, in that order, or nothing", () => {
  assert.equal(marker({ status: "running", unread: 1 }), "running");
  assert.equal(marker({ status: "error", unread: 1 }), "error");
  assert.equal(marker({ status: "done", unread: 1 }), "unread");
  assert.equal(marker({ status: "done", unread: 0 }), null);
  assert.equal(marker({}), null);
});

test("the filter needs every word in the title, ignoring case", () => {
  const rows = [{ title: "CAR-T literature watch" }, { title: "Random numbers" }];
  assert.deepEqual(filterSessions(rows, "car lit").map((r) => r.title), ["CAR-T literature watch"]);
  assert.equal(filterSessions(rows, "  ").length, 2);
  assert.equal(filterSessions(rows, "zzz").length, 0);
});
