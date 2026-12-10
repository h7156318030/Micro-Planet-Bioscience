// The standing permissions filter on the settings page (run: npm test in web/).
import { test } from "node:test";
import assert from "node:assert/strict";
import { filterGrants, grantScopeCounts } from "../src/lib/grants.ts";

const grants = [
  { scope: "global", key: "", tool: "pubmed" },
  { scope: "project", key: "p1", tool: "db" },
  { scope: "conversation", key: "c1", tool: "db" },
  { scope: "project", key: "p2", tool: "api" },
];

test("the filter keeps only the chosen scope; all keeps every one", () => {
  assert.equal(filterGrants(grants, "all").length, 4);
  assert.deepEqual(filterGrants(grants, "project").map((g) => g.key), ["p1", "p2"]);
  assert.deepEqual(filterGrants(grants, "global").map((g) => g.tool), ["pubmed"]);
  assert.equal(filterGrants([], "project").length, 0);
});

test("the counts add up per scope and ignore unknown scopes", () => {
  assert.deepEqual(grantScopeCounts(grants), { global: 1, project: 2, conversation: 1 });
  assert.deepEqual(grantScopeCounts([{ scope: "other" }]), { global: 0, project: 0, conversation: 0 });
});
