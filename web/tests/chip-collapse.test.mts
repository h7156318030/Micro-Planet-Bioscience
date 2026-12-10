// A source named twice in a row is one citation chip (run: npm test in web/).
import { test } from "node:test";
import assert from "node:assert/strict";
import { collapseRepeatedChips } from "../src/lib/chip-collapse.ts";

const chip = (n: number, tip = "A title") => `[\\[${n}\\]](https://pubmed.ncbi.nlm.nih.gov/42995488/ "${tip}")`;

test("a bold first mention followed by a plain one is one chip (the case in the table)", () => {
  assert.equal(collapseRepeatedChips(`Chen H, et al. 2026. **${chip(1)}**; ${chip(1)}`), `Chen H, et al. 2026. **${chip(1)}**`);
});

test("a plain repeat after a separator is removed, and different sources are kept", () => {
  assert.equal(collapseRepeatedChips(`${chip(1)}; ${chip(1)}`), chip(1));
  assert.equal(collapseRepeatedChips(`${chip(1)}, ${chip(2)}`), `${chip(1)}, ${chip(2)}`);
});

test("a run of three is one chip", () => {
  assert.equal(collapseRepeatedChips(`${chip(3)} ${chip(3)} / ${chip(3)}`), chip(3));
});

test("a repeat with the bold mark on the second leaves no empty bold behind", () => {
  assert.equal(collapseRepeatedChips(`${chip(1)}; **${chip(1)}**`), chip(1));
});

test("the same number far apart is kept, and a title with brackets still matches", () => {
  const far = `${chip(1)} and then some words ${chip(1)}`;
  assert.equal(collapseRepeatedChips(far), far);
  const weak = chip(2, "Paper (not in this run's tool output, but confirmed to exist)");
  assert.equal(collapseRepeatedChips(`${weak}; ${weak}`), weak);
});
