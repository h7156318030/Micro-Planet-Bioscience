import assert from "node:assert/strict";
import { test } from "node:test";
import { MARGIN, MIN_SIZE, clampSize, dragSize, parseSize, stepSize } from "../src/lib/preview-size.ts";

const screen = { w: 1400, h: 900 };

test("the window stays inside the screen and above the minimum", () => {
  assert.deepEqual(clampSize({ w: 5000, h: 5000 }, screen), { w: 1400 - 2 * MARGIN, h: 900 - 2 * MARGIN });
  assert.deepEqual(clampSize({ w: 10, h: 10 }, screen), MIN_SIZE);
  assert.deepEqual(clampSize({ w: 800, h: 600 }, screen), { w: 800, h: 600 });
});

test("a tiny screen never makes the minimum impossible", () => {
  const r = clampSize({ w: 100, h: 100 }, { w: 300, h: 200 });
  assert.equal(r.w, MIN_SIZE.w);
  assert.equal(r.h, MIN_SIZE.h);
});

test("larger and smaller steps change both sides and come back", () => {
  const a = stepSize({ w: 800, h: 600 }, 1, screen);
  assert.ok(a.w > 800 && a.h > 600);
  const b = stepSize(a, -1, screen);
  assert.ok(Math.abs(b.w - 800) <= 1 && Math.abs(b.h - 600) <= 1);
});

test("a step cannot pass the screen or the minimum", () => {
  let s = { w: 800, h: 600 };
  for (let i = 0; i < 20; i++) s = stepSize(s, 1, screen);
  assert.deepEqual(s, { w: 1368, h: 868 });
  for (let i = 0; i < 40; i++) s = stepSize(s, -1, screen);
  assert.deepEqual(s, MIN_SIZE);
});

test("dragging the corner moves the edge twice as far, because the window is centred", () => {
  assert.deepEqual(dragSize({ w: 800, h: 600 }, 50, 20, screen), { w: 900, h: 640 });
  assert.deepEqual(dragSize({ w: 800, h: 600 }, -2000, -2000, screen), MIN_SIZE);
});

test("a kept size is read back, and anything else is none", () => {
  assert.deepEqual(parseSize('{"w":700,"h":500}'), { w: 700, h: 500 });
  assert.equal(parseSize(null), null);
  assert.equal(parseSize(""), null);
  assert.equal(parseSize("nope"), null);
  assert.equal(parseSize('{"w":-1,"h":500}'), null);
  assert.equal(parseSize('{"w":"700","h":500}'), null);
});
