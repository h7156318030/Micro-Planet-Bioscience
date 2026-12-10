import assert from "node:assert/strict";
import { test } from "node:test";
import { MAX_TICKS, activeTurnId, railTurns } from "../src/lib/message-rail.ts";

const turn = (id: string, prompt: string, answer?: string) => ({
  id,
  prompt,
  created: 0,
  status: "done",
  events: answer ? [{ type: "answer", text: answer, seq: 1 }] : [],
}) as never;

test("each message is a row: the question's first line and the start of the answer", () => {
  const rows = railTurns([turn("a", "\n  First question\nmore", "## Core\nresult   text"), turn("b", "Second")]);
  assert.deepEqual(rows[0], { id: "a", title: "First question", snippet: "## Core result text" });
  assert.deepEqual(rows[1], { id: "b", title: "Second", snippet: "" });
});

test("long titles and answers are cut", () => {
  const [r] = railTurns([turn("a", "q".repeat(300), "w".repeat(900))]);
  assert.equal(r.title.length, 80);
  assert.equal(r.snippet.length, 140);
});

test("the message being read is the last one whose top is above the line", () => {
  const tops = [{ id: "a", top: -900 }, { id: "b", top: -200 }, { id: "c", top: 300 }];
  assert.equal(activeTurnId(tops, 120), "b");
  assert.equal(activeTurnId([{ id: "a", top: 400 }], 120), "a"); // nothing above the line yet: the first
  assert.equal(activeTurnId([], 120), null);
  assert.ok(MAX_TICKS >= 20);
});
