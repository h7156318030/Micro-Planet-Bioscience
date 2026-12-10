// The replay of a finished conversation: the first N events are shown, and each step waits for the time the task really took.
// Run: npm test in web/.
import { test } from "node:test";
import assert from "node:assert/strict";
import { nextDelay, totalEvents, visibleTurns } from "../src/lib/replay.ts";

const ev = (seq: number, ts: number) => ({ type: "code", language: "python", code: `# ${seq}`, seq, ts });
const turns = [
  { id: "t1", prompt: "first", created: 0, status: "done", events: [ev(0, 10), ev(1, 11)] },
  { id: "t2", prompt: "second", created: 0, status: "done", events: [ev(2, 20), ev(3, 21), ev(4, 22)] },
] as never;

test("the total counts the events of every task", () => {
  assert.equal(totalEvents(turns), 5);
});

test("the replay shows the first events and cuts the task they fall in", () => {
  const shown = visibleTurns(turns, 3);
  assert.equal(shown.length, 2);
  assert.equal(shown[0].events.length, 2);
  assert.equal(shown[1].events.length, 1);
  assert.equal(shown[1].id, "t2");
});

test("at the start nothing is shown, and at the end everything is", () => {
  assert.equal(visibleTurns(turns, 0).length, 0);
  const all = visibleTurns(turns, 5);
  assert.equal(all.length, 2);
  assert.equal(all[1].events.length, 3);
  assert.equal(visibleTurns(turns, 99).length, 2);
});

test("a whole task that is not reached yet is left out", () => {
  const shown = visibleTurns(turns, 2);
  assert.equal(shown.length, 1);
  assert.equal(shown[0].id, "t1");
});

test("the wait is the time between the last shown step and the next one, at the chosen speed", () => {
  const events = [{ ts: 10 }, { ts: 11 }, { ts: 13 }] as never;
  assert.equal(nextDelay(events, 1, 1), 1000); // one event is shown (ts 10); the next is at 11
  assert.equal(nextDelay(events, 2, 1), 2000); // two are shown (last at 11); the next is at 13
  assert.equal(nextDelay(events, 2, 2), 1000); // the same wait at double speed
});

test("a long pause is capped, and a very short one is not shorter than a quarter second", () => {
  const events = [{ ts: 0 }, { ts: 600 }, { ts: 600.01 }] as never;
  assert.equal(nextDelay(events, 1, 1), 2500);
  assert.equal(nextDelay(events, 2, 1), 250);
});

test("a step without times waits a fixed short time", () => {
  assert.equal(nextDelay([{}, {}] as never, 1, 1), 600);
  assert.equal(nextDelay([{}] as never, 0, 1), 600);
});
