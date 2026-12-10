// S5-5 smoke tests for the look: one dark palette, chosen by data-scheme. Run: npm test in web/.
import { test } from "node:test";
import assert from "node:assert/strict";
import { BOOT_SCRIPT, resolveScheme } from "../src/lib/theme.ts";

test("an explicit appearance decides the scheme; auto without a window is light", () => {
  assert.equal(resolveScheme("dark"), "dark");
  assert.equal(resolveScheme("light"), "light");
  assert.equal(resolveScheme("auto"), "light", "no window (server render): the light palette is the default");
});

test("the boot script is valid JavaScript and sets the scheme, style and appearance", () => {
  assert.doesNotThrow(() => new Function(BOOT_SCRIPT));
  assert.match(BOOT_SCRIPT, /dataset\.scheme/);
  assert.match(BOOT_SCRIPT, /dataset\.style/);
  assert.match(BOOT_SCRIPT, /dataset\.appearance/);
  assert.match(BOOT_SCRIPT, /uiPrefs/);
});
