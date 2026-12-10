// U9 smoke tests for the helpers moved out of the workspace page (run: npm test in web/).
import { test } from "node:test";
import assert from "node:assert/strict";
import { clock, groupEvents, isDelegation, isTaskMode, mediaOf, runsOfCount } from "../src/lib/workspace.ts";

type Events = Parameters<typeof groupEvents>[0];
// Only the fields these helpers read are given; the rest of an event is not needed here.
const ev = (x: object) => x as unknown as Events[number];

test("consecutive working steps are grouped; an answer stands alone", () => {
  const groups = groupEvents([
    ev({ type: "reasoning" }),
    ev({ type: "code" }),
    ev({ type: "observation" }),
    ev({ type: "answer" }),
    ev({ type: "tool" }),
  ]);
  assert.deepEqual(
    groups.map((g) => [g.process, g.items.map((i) => i.type)]),
    [
      [true, ["reasoning", "code", "observation"]],
      [false, ["answer"]],
      [true, ["tool"]],
    ],
  );
});

test("clock shows seconds, minutes and hours", () => {
  assert.equal(clock(5), "5s");
  assert.equal(clock(65), "1m 5s");
  assert.equal(clock(3700), "1h 1m 40s");
});

test("mode and sub-agent choices accept only known values", () => {
  assert.equal(isTaskMode("plan"), true);
  assert.equal(isTaskMode("ask"), false, "the removed middle mode is read as plan by the page, not accepted here");
  assert.equal(isTaskMode(null), false);
  assert.equal(isDelegation("off"), true);
  assert.equal(isDelegation("full"), false);
});

test("runsOfCount counts the code steps", () => {
  assert.equal(runsOfCount([ev({ type: "code" }), ev({ type: "observation" }), ev({ type: "code" })]), 2);
});

test("mediaOf keeps each picture or video once, in order", () => {
  const img = { kind: "image", path: "a.png", name: "a.png" };
  const vid = { kind: "video", path: "b.mp4", name: "b.mp4" };
  const doc = { kind: "docx", path: "c.docx", name: "c.docx" };
  const events = [
    ev({ type: "observation", artifacts: [img, doc] }),
    ev({ type: "answer" }),
    ev({ type: "observation", artifacts: [vid, img] }),
  ];
  assert.deepEqual(mediaOf(events).map((a) => a.path), ["a.png", "b.mp4"]);
});
