import test from "node:test";
import assert from "node:assert/strict";
import { artifactRole, mentionedIn } from "../src/lib/artifact-role.ts";

test("a file is named only by its whole file name", () => {
  assert.equal(mentionedIn("The figure is saved as plot.png.", "plot.png"), true);
  assert.equal(mentionedIn("see `Report.PDF`, and more", "report.pdf"), true);
  assert.equal(mentionedIn("data.png was used", "a.png"), false);
  assert.equal(mentionedIn("the old report.pdf.bak", "report.pdf"), false);
});

test("a picture the answer does not name is working material when the answer names the results", () => {
  const named = { name: "volcano.png", path: "C:/r/c1/volcano.png" };
  const draft = { name: "draft_v1.png", path: "C:/r/c1/draft_v1.png" };
  assert.equal(artifactRole(named, mentionedIn("Result: volcano.png", named.name), true), "final");
  assert.equal(artifactRole(draft, mentionedIn("Result: volcano.png", draft.name), true), "intermediate");
});

test("a named file in a working folder stays working material", () => {
  const dl = { name: "paper.pdf", path: "C:/r/c1/downloads/paper.pdf" };
  assert.equal(artifactRole(dl, true, true), "intermediate");
});

test("csv and tsv outputs are final deliverables when no specific files are named", () => {
  assert.equal(artifactRole({ name: "results.csv", path: "C:/r/c1/results.csv" }, false, false), "final");
  assert.equal(artifactRole({ name: "matrix.tsv", path: "C:/r/c1/matrix.tsv" }, false, false), "final");
});
