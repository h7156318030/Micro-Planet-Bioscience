// The Files tab's groups by task (run: npm test in web/).
import { test } from "node:test";
import assert from "node:assert/strict";
import { artifactGroups, groupTitle } from "../src/lib/artifact-groups.ts";

const art = (path: string, kind = "text") => ({ name: path.split("/").pop()!, path, kind });
const turn = (id: string, prompt: string, created: number, files: ReturnType<typeof art>[]) => ({
  id,
  prompt,
  created,
  events: [{ seq: 1, ts: created, type: "observation", text: "", files: [], artifacts: files }] as never[],
});

test("files are grouped by the task that made them, the newest task first", () => {
  const groups = artifactGroups([turn("t1", "Make numbers", 10, [art("a.csv")]), turn("t2", "Plot it", 20, [art("b.png", "image")])]);
  assert.deepEqual(groups.map((g) => [g.id, g.artifacts.map((a) => a.name)]), [["t2", ["b.png"]], ["t1", ["a.csv"]]]);
});

test("a file written again by a later task belongs to that task", () => {
  const groups = artifactGroups([turn("t1", "First", 10, [art("a.csv"), art("keep.md")]), turn("t2", "Second", 20, [art("a.csv")])]);
  assert.deepEqual(groups.find((g) => g.id === "t1")?.artifacts.map((a) => a.name), ["keep.md"]);
  assert.deepEqual(groups.find((g) => g.id === "t2")?.artifacts.map((a) => a.name), ["a.csv"]);
});

test("a task with no file has no group, and working material can be left out", () => {
  const groups = artifactGroups([turn("t1", "Nothing", 5, []), turn("t2", "Shots", 6, [art("screens/x.png", "image"), art("out.csv")])], (a) => !a.path.startsWith("screens/"));
  assert.deepEqual(groups.map((g) => g.id), ["t2"]);
  assert.deepEqual(groups[0].artifacts.map((a) => a.name), ["out.csv"]);
});

test("the title is the first non-empty line of the prompt, shortened", () => {
  assert.equal(groupTitle("\n  Hello there\nsecond line"), "Hello there");
  assert.equal(groupTitle("x".repeat(100), 10), "xxxxxxxxx…");
  assert.equal(groupTitle(""), "");
});

test("multiple deliver events are merged so fallback deliver does not demote earlier results", () => {
  const groups = artifactGroups([
    {
      id: "t1",
      prompt: "Analyze data",
      created: 10,
      events: [
        { seq: 1, ts: 10, type: "deliver", files: ["report.pdf"], artifacts: [art("C:/r/c1/report.pdf", "pdf")] },
        { seq: 2, ts: 11, type: "deliver", files: ["summary.csv"], artifacts: [art("C:/r/c1/summary.csv", "table")] },
      ] as never[],
    },
  ]);
  assert.equal(groups.length, 1);
  assert.deepEqual(groups[0].artifacts.map((a) => [a.name, a.role]), [["report.pdf", "final"], ["summary.csv", "final"]]);
});
