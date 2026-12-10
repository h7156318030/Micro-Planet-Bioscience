// The version check as the Versions tab shows it. Run: npm test in web/.
import { test } from "node:test";
import assert from "node:assert/strict";
import { adoptSummary, normPath, rowFor, statusView } from "../src/lib/version-check.ts";

const row = (path: string, status = "same") => ({ path, version: 1, recorded_sha256: "a", disk_sha256: "a", status, note: "" }) as never;

test("a Windows path and the relative one the server keeps are the same file", () => {
  assert.equal(normPath("F:\\work\\c1\\panels\\fig.png"), "F:/work/c1/panels/fig.png");
  const rows = [row("results.csv"), row("panels/fig.png")];
  assert.equal(rowFor(rows, "F:\\work\\c1\\panels\\fig.png")?.path, "panels/fig.png");
  assert.equal(rowFor(rows, "results.csv")?.path, "results.csv");
});

test("a file with a longer name that only ends the same is not mixed up", () => {
  const rows = [row("results.csv")];
  assert.equal(rowFor(rows, "F:/work/c1/old_results.csv"), null);
});

test("a file that is not versioned has no row", () => {
  assert.equal(rowFor([], "a.csv"), null);
});

test("only a changed file can be kept as a new version", () => {
  assert.equal(statusView("changed").canKeep, true);
  for (const s of ["same", "missing", "blob_missing", "blob_corrupt"] as const) assert.equal(statusView(s).canKeep, false, s);
});

test("the tone says whether the person should worry", () => {
  assert.equal(statusView("same").tone, "ok");
  assert.equal(statusView("changed").tone, "warn");
  assert.equal(statusView("blob_corrupt").tone, "warn");
  assert.equal(statusView("missing").tone, "soft");
});

test("the adoption summary counts folders and separates the ones that failed", () => {
  assert.deepEqual(adoptSummary({ files: 14, adopted: { a: ["x.csv", "y.csv"], b: ["z.png"] } }), { files: 14, folders: 2, errors: 0 });
  assert.deepEqual(adoptSummary({ files: 1, adopted: { a: ["x.csv"], b: ["error: OSError"] } }), { files: 1, folders: 1, errors: 1 });
  assert.deepEqual(adoptSummary({ files: 0, adopted: {} }), { files: 0, folders: 0, errors: 0 });
});
