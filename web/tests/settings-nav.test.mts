// Settings navigation: streamlined v0.2.0 grouping, legacy aliases, and search (run: npm test in web/).
import { test } from "node:test";
import assert from "node:assert/strict";
import { SETTINGS_GROUPS, filterSettings, resolveSection, searchSettings } from "../src/lib/settings-nav.ts";

const plain = (s: string) => s;
const ids = () => SETTINGS_GROUPS.flatMap((g) => g.items.map((i) => i.id));

test("every section appears exactly once", () => {
  const all = ids();
  assert.equal(new Set(all).size, all.length);
  assert.equal(all.length, 12);
});

test("groups are AI, Workspace and System, in that order", () => {
  assert.deepEqual(
    SETTINGS_GROUPS.map((g) => g.label),
    ["AI", "Workspace", "System"],
  );
});

test("Proactive OS Agent is exposed in AI navigation and non-functional stubs are removed", () => {
  const all = ids();
  assert.ok(all.includes("proactive"));
  assert.equal(resolveSection("proactive"), "proactive");
  assert.ok(!all.includes("compute"));
  assert.ok(!all.includes("classification"));
  assert.equal(resolveSection("compute"), null);
  assert.equal(resolveSection("classification"), null);
});

test("legacy links resolve cleanly to their consolidated section", () => {
  assert.equal(resolveSection("updates"), "general");
  assert.equal(resolveSection("diagnostics"), "general");
  assert.equal(resolveSection("runtime"), "general");
  assert.equal(resolveSection("usage"), "general");
  assert.equal(resolveSection("data"), "general");
  assert.equal(resolveSection("archived"), "general");
  assert.equal(resolveSection("notifications"), "general");
  assert.equal(resolveSection("personalization"), "profile");
  assert.equal(resolveSection("remote"), "network");
});

test("a known section resolves to itself, an unknown one to null", () => {
  assert.equal(resolveSection("models"), "models");
  assert.equal(resolveSection("nope"), null);
  assert.equal(resolveSection(""), null);
  assert.equal(resolveSection(null), null);
});

test("an empty search keeps every group and item", () => {
  assert.deepEqual(filterSettings("  "), SETTINGS_GROUPS);
});

test("a search keeps only matching items and drops empty groups", () => {
  const found = filterSettings("model");
  assert.deepEqual(found.map((g) => g.label), ["AI"]);
  assert.deepEqual(found[0].items.map((i) => i.id), ["models"]);
});

test("a search that matches nothing returns no groups", () => {
  assert.deepEqual(filterSettings("zzzz"), []);
});

test("search finds tabs and matches Chinese translations", () => {
  assert.deepEqual(searchSettings("  ", plain), []);
  const found = searchSettings("api key", plain);
  assert.ok(found.some((h) => h.section === "models" && h.tab === "add"));
  const zh = (s: string) => (s === "Model selection" ? "模型选择" : s);
  const zhFound = searchSettings("模型选择", zh);
  assert.deepEqual(zhFound.map((h) => `${h.section}:${h.tab}`), ["models:installed"]);
});

test("key settings terms resolve to their exact tabs", () => {
  const where = (query: string) => searchSettings(query, plain).map((h) => `${h.section}:${h.tab ?? ""}`);
  assert.ok(where("allowlist").includes("network:"), "allowlist");
  assert.ok(where("system operator").includes("proactive:jobs"), "system operator");
  assert.ok(where("kilo").includes("models:installed"), "kilo");
  assert.ok(where("rscript").includes("general:runtime"), "rscript");
  assert.ok(where("doi").includes("agent:review"), "doi");
  assert.ok(where("version history").includes("general:data"), "version history");
});
