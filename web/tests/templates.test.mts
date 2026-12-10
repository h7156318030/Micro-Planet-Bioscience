// Library templates: every one has both languages, a unique id, a group, and at least one [blank] to fill in.
import { test } from "node:test";
import assert from "node:assert/strict";
import { TEMPLATES, TEMPLATE_GROUPS, templateText } from "../src/lib/templates.ts";

test("every template has a unique id, a known group and text in both languages", () => {
  const ids = TEMPLATES.map((x) => x.id);
  assert.equal(new Set(ids).size, ids.length);
  for (const x of TEMPLATES) {
    assert.ok(TEMPLATE_GROUPS.includes(x.group), x.id);
    for (const field of [x.title, x.yields, x.prompt]) {
      assert.ok(field.en.trim() && field.zh.trim(), x.id);
    }
  }
});

test("every prompt has a bracketed part to fill in, in both languages", () => {
  for (const x of TEMPLATES) {
    assert.match(x.prompt.en, /\[[^\]]+\]/, x.id);
    assert.match(x.prompt.zh, /\[[^\]]+\]/, x.id);
  }
});

test("the text follows the interface language", () => {
  const x = TEMPLATES[0];
  assert.equal(templateText(x, "en"), x.prompt.en);
  assert.equal(templateText(x, "zh"), x.prompt.zh);
});
