import { test } from "node:test";
import assert from "node:assert/strict";
import { baseName, dirName, groupByFolder, markWords, previewKind, queryWords, sortMaterial } from "../src/lib/library-files.ts";

const row = (rel: string, size = 1, mtime = 1) => ({ rel, kind: "pdf", size, mtime });

test("a path is split into the folder and the name", () => {
  assert.equal(baseName("国际ICH/ICH_Q5A.pdf"), "ICH_Q5A.pdf");
  assert.equal(dirName("国际ICH/ICH_Q5A.pdf"), "国际ICH");
  assert.equal(dirName("README.md"), "");
  assert.equal(dirName("a/b/c.txt"), "a/b");
});

test("files are grouped by folder, the top level first and the folders in name order", () => {
  const groups = groupByFolder([row("b/2.pdf"), row("README.md"), row("a/1.pdf"), row("b/1.pdf")]);
  assert.deepEqual(groups.map((g) => g.dir), ["", "a", "b"]);
  assert.deepEqual(groups[2].rows.map((r) => r.rel), ["b/2.pdf", "b/1.pdf"]);
});

test("sorting by name reads numbers as numbers; by date and size the largest or newest comes first", () => {
  const rows = [row("x/file10.pdf", 5, 10), row("x/file2.pdf", 9, 20), row("x/File3.pdf", 1, 30)];
  assert.deepEqual(sortMaterial(rows, "name").map((r) => baseName(r.rel)), ["file2.pdf", "File3.pdf", "file10.pdf"]);
  assert.deepEqual(sortMaterial(rows, "new").map((r) => baseName(r.rel)), ["File3.pdf", "file2.pdf", "file10.pdf"]);
  assert.deepEqual(sortMaterial(rows, "size").map((r) => baseName(r.rel)), ["file2.pdf", "file10.pdf", "File3.pdf"]);
  assert.deepEqual(rows.map((r) => baseName(r.rel)), ["file10.pdf", "file2.pdf", "File3.pdf"]);
});

test("the query words are the ones the server searches for, Chinese runs kept whole", () => {
  assert.deepEqual(queryWords("Viral safety 病毒安全性 and Q5A"), ["viral", "safety", "病毒安全性", "q5a"]);
  assert.deepEqual(queryWords("a b"), []);
});

test("the words found in a snippet are marked, whatever their case, and the text is kept whole", () => {
  const pieces = markWords("Viral safety of cell lines: viral testing", ["viral"]);
  assert.deepEqual(pieces.filter((p) => p.hit).map((p) => p.text), ["Viral", "viral"]);
  assert.equal(pieces.map((p) => p.text).join(""), "Viral safety of cell lines: viral testing");
  assert.deepEqual(markWords("病毒安全性评价", ["病毒安全性"]).map((p) => p.hit), [true, false]);
  assert.deepEqual(markWords("nothing here", ["zzz"]), [{ text: "nothing here", hit: false }]);
  assert.deepEqual(markWords("abc", []), [{ text: "abc", hit: false }]);
});

test("what can be previewed follows the extension", () => {
  assert.equal(previewKind("a/B.PDF"), "pdf");
  assert.equal(previewKind("scan.png"), "image");
  assert.equal(previewKind("索引.csv"), "text");
  assert.equal(previewKind("model.pptx"), "none");
});
