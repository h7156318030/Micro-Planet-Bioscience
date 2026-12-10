// How a file is looked at (run: npm test in web/).
import { test } from "node:test";
import assert from "node:assert/strict";
import { extensionOf, neighbour, previewKind } from "../src/lib/previewable.ts";

test("Word, PowerPoint and Excel files are drawn as pages, whatever the case of the extension", () => {
  for (const name of ["杭州介绍_版式修订稿.docx", "deck.PPTX", "table.xlsx", "old.doc", "slides.ppt"]) assert.equal(previewKind(name), "office", name);
});

test("pictures, video, PDF, web pages, tables and text each have their own view", () => {
  assert.equal(previewKind("a.PNG"), "image");
  assert.equal(previewKind("in_vivo_gene_editing_weekly_explainer.mp4"), "video");
  assert.equal(previewKind("paper.pdf"), "pdf");
  assert.equal(previewKind("page.html"), "html");
  assert.equal(previewKind("rows.csv"), "table");
  assert.equal(previewKind("protocol-notes.md"), "text");
});

test("a file that cannot be shown is null, and a name without an extension is not mistaken for one", () => {
  assert.equal(previewKind("archive.zip"), null);
  assert.equal(previewKind("docx"), null);
  assert.equal(extensionOf("README"), "");
  assert.equal(extensionOf("a.b.c.TXT"), "txt");
});

test("moving through the previewable files stops at both ends and does nothing for a file that is not in the list", () => {
  assert.equal(neighbour(5, 2, 1), 3);
  assert.equal(neighbour(5, 2, -1), 1);
  assert.equal(neighbour(5, 4, 1), null);
  assert.equal(neighbour(5, 0, -1), null);
  assert.equal(neighbour(5, -1, 1), null);
  assert.equal(neighbour(0, 0, 1), null);
});
