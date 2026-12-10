import assert from "node:assert/strict";
import { test } from "node:test";
import { artifactRole, mentionedIn } from "../src/lib/artifact-role.ts";

const f = (path: string) => ({ path, name: path.split("/").pop() });

test("the working files of a search run are working material", () => {
  for (const p of ["/w/medrxiv_2026_11_22_23.json", "/w/pubmed_search.json", "/w/execution_trace/trace.ipynb", "/w/execution_trace/versions.json", "/w/helper.py", "/w/hits.csv", "/w/notes.txt"]) {
    assert.equal(artifactRole(f(p), false), "intermediate", p);
  }
});

test("documents, slides, sheets, pictures and video are results", () => {
  for (const p of ["/w/review.docx", "/w/deck.pptx", "/w/table.xlsx", "/w/fig1.png", "/w/clip.mp4", "/w/page.html", "/w/paper.pdf"]) assert.equal(artifactRole(f(p), false), "final", p);
  assert.equal(artifactRole(f("/w/weekly_report.md"), false), "final");
  assert.equal(artifactRole(f("/w/scratch-notes.md"), false), "intermediate");
});

test("a file the answer names is a result, unless it sits in a working folder", () => {
  assert.equal(artifactRole(f("/w/hits.csv"), true), "final");
  assert.equal(artifactRole(f("/w/execution_trace/trace.ipynb"), true), "intermediate");
  assert.equal(artifactRole(f("/w/checkpoints/part1.png"), false), "intermediate");
});

test("a name is found in the answer whatever its case", () => {
  assert.equal(mentionedIn("See Hits.CSV for the list", "hits.csv"), true);
  assert.equal(mentionedIn("nothing here", "hits.csv"), false);
  assert.equal(mentionedIn("anything", ""), false);
});

test("the plan a complex task writes first is in front, not working material", () => {
  assert.equal(artifactRole(f("/w/38bc8598de99/plan.md"), false), "final");
  assert.equal(artifactRole(f("/w/execution_trace/plan.md"), false), "intermediate"); // inside a working folder it stays working material
  assert.equal(artifactRole(f("/w/my_plan_notes.md"), false), "intermediate");
});
