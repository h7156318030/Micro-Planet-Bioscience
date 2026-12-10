// The generated files grouped by task, and the skills grouped by source (run: npm test in web/).
import { test } from "node:test";
import assert from "node:assert/strict";
import { groupByTask, groupSkills } from "../src/lib/file-groups.ts";

const f = (name: string, session_id: string, session_title: string, time: number) => ({ name, path: name, session_id, session_title, time });

test("files are grouped by their task, the newest task first, the newest file first", () => {
  const groups = groupByTask([f("a.csv", "t1", "Random numbers", 10), f("b.png", "t2", "Plot", 30), f("c.md", "t1", "Random numbers", 20)]);
  assert.deepEqual(groups.map((g) => g.sessionId), ["t2", "t1"]);
  assert.deepEqual(groups[1].files.map((x) => x.name), ["c.md", "a.csv"]);
  assert.equal(groups[1].time, 20);
  assert.equal(groups[1].title, "Random numbers");
});

test("a task without a title is named by its id; no files gives no groups", () => {
  assert.equal(groupByTask([f("x", "t9", "", 1)])[0].title, "t9");
  assert.deepEqual(groupByTask([]), []);
});

test("skills are grouped into curated (built-in) and mine; an empty group is left out", () => {
  const skills = [{ id: "a", source: "builtin" }, { id: "b", source: "mine" }, { id: "c", source: "builtin" }];
  assert.deepEqual(groupSkills(skills).map((g) => [g.key, g.items.map((s) => s.id)]), [
    ["curated", ["a", "c"]],
    ["mine", ["b"]],
  ]);
  assert.deepEqual(groupSkills([{ id: "a", source: "builtin" }]).map((g) => g.key), ["curated"]);
  assert.deepEqual(groupSkills([]), []);
});
