// Marked spots on figures (lib/figure-spot.ts): the quote format the agent reads, and the click arithmetic.
import { test } from "node:test";
import assert from "node:assert/strict";
import { parseSpot, spotFromClick, spotQuote } from "../src/lib/figure-spot.ts";

test("a spot round-trips through its quote", () => {
  const q = spotQuote({ x: 32.46, y: 58 });
  assert.equal(q, "spot x=32.5% y=58%");
  assert.deepEqual(parseSpot(q), { x: 32.5, y: 58 });
});

test("values outside the picture are clamped", () => {
  assert.equal(spotQuote({ x: -4, y: 130 }), "spot x=0% y=100%");
});

test("an ordinary quote is not a spot", () => {
  assert.equal(parseSpot("the sentence the reader selected"), null);
});

test("a click becomes percentages of the picture's box", () => {
  const box = { left: 100, top: 50, width: 400, height: 200 };
  assert.deepEqual(spotFromClick(300, 150, box), { x: 50, y: 50 });
  assert.equal(spotFromClick(300, 150, { ...box, width: 0 }), null);
});
