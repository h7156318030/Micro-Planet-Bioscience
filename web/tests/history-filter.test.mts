// U6 smoke tests for the task list's filter rules (run: npm test in web/).
import { test } from "node:test";
import assert from "node:assert/strict";
import { applyFilters, dayBucket, isStatusFilter, isTimeFilter, matchesTime, statusKind } from "../src/components/history/history-filter.ts";

// Wednesday 13 Nov 2026, 12:00 local time.
const NOW = new Date(2026, 10, 13, 12, 0).getTime();
const secs = (msAgo: number) => (NOW - msAgo) / 1000;
const HOUR = 3_600_000;
const DAY = 24 * HOUR;

type Row = { id: string; title: string; created: number; updated: number; status?: string | null; archived?: number };
const row = (id: string, updated: number, status: string | null = "done", archived = 0): Row => ({ id, title: id, created: updated, updated, status, archived });

test("statusKind maps the stored statuses to the four filter groups", () => {
  assert.equal(statusKind({ status: "done" }), "done");
  assert.equal(statusKind({ status: "error" }), "failed");
  assert.equal(statusKind({ status: "cancelled" }), "stopped");
  assert.equal(statusKind({ status: "running" }), "running");
  assert.equal(statusKind({ status: "interrupted" }), "open");
  assert.equal(statusKind({ status: null }), "open");
  assert.equal(statusKind({ status: "done" }, true), "running", "a live task counts as running even if the stored status lags");
});

test("dayBucket puts a timestamp in the same group the list shows", () => {
  assert.equal(dayBucket(secs(HOUR), NOW), "Today");
  assert.equal(dayBucket(secs(DAY + 2 * HOUR), NOW), "Yesterday");
  assert.equal(dayBucket(secs(4 * DAY), NOW), "Within 7 days");
  assert.equal(dayBucket(secs(20 * DAY), NOW), "Earlier");
});

test("matchesTime: today, last seven days, earlier", () => {
  const today = secs(HOUR);
  const threeDays = secs(3 * DAY);
  const twentyDays = secs(20 * DAY);
  assert.equal(matchesTime(today, "all", NOW), true);
  assert.equal(matchesTime(today, "today", NOW), true);
  assert.equal(matchesTime(threeDays, "today", NOW), false);
  assert.equal(matchesTime(threeDays, "week", NOW), true);
  assert.equal(matchesTime(twentyDays, "week", NOW), false);
  assert.equal(matchesTime(twentyDays, "older", NOW), true);
  assert.equal(matchesTime(today, "older", NOW), false);
});

test("applyFilters keeps active sessions unless the archive view is on", () => {
  const rows = [row("a", secs(HOUR)), row("b", secs(HOUR), "done", 1)];
  const base = { status: "all" as const, time: "all" as const, now: NOW };
  assert.deepEqual(applyFilters(rows, null, { ...base, archived: false }).map((r) => r.id), ["a"]);
  assert.deepEqual(applyFilters(rows, null, { ...base, archived: true }).map((r) => r.id), ["b"]);
});

test("applyFilters combines the status and time filters", () => {
  const rows = [
    row("done-today", secs(HOUR), "done"),
    row("failed-today", secs(2 * HOUR), "error"),
    row("done-old", secs(20 * DAY), "done"),
    row("stopped-week", secs(3 * DAY), "cancelled"),
  ];
  const f = { archived: false, now: NOW };
  assert.deepEqual(applyFilters(rows, null, { ...f, status: "done", time: "all" }).map((r) => r.id), ["done-today", "done-old"]);
  assert.deepEqual(applyFilters(rows, null, { ...f, status: "done", time: "today" }).map((r) => r.id), ["done-today"]);
  assert.deepEqual(applyFilters(rows, null, { ...f, status: "failed", time: "week" }).map((r) => r.id), ["failed-today"]);
  assert.deepEqual(applyFilters(rows, null, { ...f, status: "all", time: "week" }).map((r) => r.id), ["done-today", "failed-today", "stopped-week"]);
});

test("the running filter follows the live task id", () => {
  const rows = [row("live", secs(HOUR), "done"), row("other", secs(HOUR), "done")];
  const out = applyFilters(rows, "live", { status: "running", time: "all", archived: false, now: NOW });
  assert.deepEqual(out.map((r) => r.id), ["live"]);
});

test("the filter values read from storage are checked", () => {
  assert.equal(isStatusFilter("failed"), true);
  assert.equal(isStatusFilter("bogus"), false);
  assert.equal(isTimeFilter("week"), true);
  assert.equal(isTimeFilter(undefined), false);
});
