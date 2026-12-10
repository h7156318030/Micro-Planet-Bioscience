import assert from "node:assert/strict";
import { test } from "node:test";
import { parentPage, TASKS } from "../src/lib/parent-page.ts";

test("a sub-page goes to the page it hangs under", () => {
  assert.equal(parentPage("/apps", ""), "/mounts?tab=mcp");
  assert.equal(parentPage("/local-apps", ""), "/mounts?tab=apps");
  assert.equal(parentPage("/skills", "?cat=skills"), "/mounts?tab=skills");
  assert.equal(parentPage("/skills", ""), "/mounts?tab=skills");
  assert.equal(parentPage("/skills", "?cat=database"), "/mounts?tab=connectors");
  assert.equal(parentPage("/papers", "?id=3"), "/knowledge");
});

test("a module's own page goes to the tasks", () => {
  for (const p of ["/files", "/knowledge", "/mounts", "/schedules", "/project"]) assert.equal(parentPage(p, ""), TASKS);
  assert.equal(parentPage("/skills", "?cat=tools"), TASKS);
  assert.equal(TASKS, "/?task=1"); // the task page, never the project list
});

test("an unknown page has no fixed parent", () => {
  assert.equal(parentPage("/somewhere-else", ""), null);
});
