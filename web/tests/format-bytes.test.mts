// Byte figures in the storage card (run: npm test in web/).
import { test } from "node:test";
import assert from "node:assert/strict";
import { formatBytes } from "../src/lib/format-bytes.ts";

test("small counts stay in bytes", () => {
  assert.equal(formatBytes(0), "0 B");
  assert.equal(formatBytes(1023), "1023 B");
});

test("kilobytes and megabytes get one decimal below ten, none above", () => {
  assert.equal(formatBytes(1024), "1.0 KB");
  assert.equal(formatBytes(1536), "1.5 KB");
  assert.equal(formatBytes(632 * 1024 * 1024), "632 MB");
  assert.equal(formatBytes(5 * 1024 * 1024), "5.0 MB");
});

test("gigabytes and terabytes use their own units", () => {
  assert.equal(formatBytes(2 * 1024 ** 3), "2.0 GB");
  assert.equal(formatBytes(3 * 1024 ** 4), "3.0 TB");
});

test("a negative or non-numeric size reads as zero rather than a nonsense figure", () => {
  assert.equal(formatBytes(-5), "0 B");
  assert.equal(formatBytes(Number.NaN), "0 B");
});
