import { test } from "node:test";
import assert from "node:assert/strict";
import { classOf, countByClass, extension, filterFiles, sortFiles, totalSize } from "../src/lib/file-kinds.ts";

test("the kind comes from the extension, ignoring case", () => {
  assert.equal(classOf("Figure1.PNG"), "image");
  assert.equal(classOf("counts.csv"), "table");
  assert.equal(classOf("report.docx"), "document");
  assert.equal(classOf("run.py"), "code");
  assert.equal(classOf("archive.tar.gz"), "other");
  assert.equal(classOf("README"), "other");
});

test("a leading dot is not an extension", () => {
  assert.equal(extension(".env"), "");
  assert.equal(extension("a.b.c.CSV"), "csv");
});

test("filtering by kind and by every word of the search, also in the extra text", () => {
  const rows = [
    { name: "volcano.png", size: 10, time: 3, task: "RNA-seq" },
    { name: "volcano.csv", size: 20, time: 2, task: "RNA-seq" },
    { name: "notes.md", size: 5, time: 1, task: "Darwin" },
  ];
  assert.deepEqual(filterFiles(rows, "image", "").map((r) => r.name), ["volcano.png"]);
  assert.deepEqual(filterFiles(rows, "", "volcano rna", (r) => r.task).map((r) => r.name), ["volcano.png", "volcano.csv"]);
  assert.deepEqual(filterFiles(rows, "", "darwin", (r) => r.task).map((r) => r.name), ["notes.md"]);
  assert.equal(filterFiles(rows, "", "").length, 3);
});

test("sorting by newest, name and size does not change the input", () => {
  const rows = [{ name: "b2.txt", size: 5, time: 1 }, { name: "b10.txt", size: 50, time: 9 }, { name: "a.txt", size: 20, time: 5 }];
  assert.deepEqual(sortFiles(rows, "new").map((r) => r.name), ["b10.txt", "a.txt", "b2.txt"]);
  assert.deepEqual(sortFiles(rows, "name").map((r) => r.name), ["a.txt", "b2.txt", "b10.txt"]);
  assert.deepEqual(sortFiles(rows, "size").map((r) => r.name), ["b10.txt", "a.txt", "b2.txt"]);
  assert.equal(rows[0].name, "b2.txt");
});

test("counts per kind and the total size, with missing sizes as zero", () => {
  const rows = [{ name: "a.png", size: 100 }, { name: "b.png" }, { name: "c.csv", size: null }, { name: "d.xyz", size: 1 }];
  assert.deepEqual(countByClass(rows), { image: 2, table: 1, document: 0, code: 0, other: 1 });
  assert.equal(totalSize(rows), 101);
});
