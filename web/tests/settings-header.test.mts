// Every settings page has a group, a name and one sentence of purpose (run: npm test in web/).
import { test } from "node:test";
import assert from "node:assert/strict";
import { SECTION_PURPOSE, SETTINGS_GROUPS, groupOf, labelOf } from "../src/lib/settings-nav.ts";

test("every section has one sentence of purpose", () => {
  for (const g of SETTINGS_GROUPS) {
    for (const i of g.items) {
      const text = SECTION_PURPOSE[i.id];
      assert.ok(text && text.endsWith("."), `${i.id} needs a purpose sentence`);
    }
  }
});

test("a section knows its group and its name", () => {
  assert.equal(groupOf("models"), "AI");
  assert.equal(labelOf("credentials"), "Credentials");
  assert.equal(groupOf("nope"), null);
});
