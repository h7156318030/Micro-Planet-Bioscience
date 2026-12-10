// Screenshots the agent took are working material: they are left out of the answer's pictures, the Files list and the file count.
// Run: npm test in web/.
import { test } from "node:test";
import assert from "node:assert/strict";
import { isWorkingPicture, mediaOf } from "../src/lib/workspace.ts";
import { completionOf } from "../src/lib/completion.ts";

const shot = { name: "screen-1.png", path: "C:\\Projects\\Micro-Planet-Bioscience\\ui_data\\computer_shots\\screen-1.png", kind: "image", mtime: 1, size: 1 };
const chart = { name: "chart.png", path: "results/c1/chart.png", kind: "image", mtime: 1, size: 1 };
const observation = (artifacts: unknown[]) => ({ type: "observation", text: "", files: [], artifacts });

test("screenshots are recognised by their folder, whichever slash is used", () => {
  assert.equal(isWorkingPicture(shot), true);
  assert.equal(isWorkingPicture({ path: "ui_data/browser_shots/page-1.png" }), true);
  assert.equal(isWorkingPicture(chart), false);
});

test("the answer's pictures leave out screenshots and keep the charts", () => {
  const events = [observation([shot, chart])];
  assert.deepEqual(mediaOf(events as never).map((a) => a.name), ["chart.png"]);
});

test("the file count of a finished task leaves out screenshots", () => {
  const counted = completionOf([observation([shot, chart])] as never);
  assert.equal(counted.artifacts, 1);
});
