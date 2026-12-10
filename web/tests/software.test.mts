// The software list: installed and missing are told apart, and an unchecked entry is claimed neither way (run: npm test in web/).
import { test } from "node:test";
import assert from "node:assert/strict";
import { softwareCounts, softwareRows } from "../src/lib/software.ts";

const rows = [
  { name: "pysam", description: "BAM files", installed: false },
  { name: "scanpy", description: "single cell", installed: true },
  { name: "mystery", description: "not checked" },
];

test("counts keep an unchecked entry out of both groups", () => {
  assert.deepEqual(softwareCounts(rows), { all: 3, installed: 1, missing: 1 });
});

test("a filter and a search pick the rows, installed ones first", () => {
  assert.deepEqual(softwareRows(rows, "all", "").map((r) => r.name), ["scanpy", "mystery", "pysam"]);
  assert.deepEqual(softwareRows(rows, "missing", "").map((r) => r.name), ["pysam"]);
  assert.deepEqual(softwareRows(rows, "installed", "").map((r) => r.name), ["scanpy"]);
  assert.deepEqual(softwareRows(rows, "all", "bam").map((r) => r.name), ["pysam"]);
});
