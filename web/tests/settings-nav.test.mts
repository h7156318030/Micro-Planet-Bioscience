// Settings navigation: grouping, old links, and search (run: npm test in web/).
import { test } from "node:test";
import assert from "node:assert/strict";
import { SETTINGS_GROUPS, filterSettings, resolveSection, searchSettings } from "../src/lib/settings-nav.ts";

const plain = (s: string) => s;

const ids = () => SETTINGS_GROUPS.flatMap((g) => g.items.map((i) => i.id));

test("every section appears exactly once", () => {
  const all = ids();
  assert.equal(new Set(all).size, all.length);
});

test("groups are You, AI, Connections, Workspace and System, in that order (System is used least, so it is last)", () => {
  assert.deepEqual(
    SETTINGS_GROUPS.map((g) => g.label),
    ["You", "AI", "Connections", "Workspace", "System"],
  );
});

test("System holds Appearance, General (which keeps what used to be two pages) and Notifications", () => {
  const system = SETTINGS_GROUPS.find((g) => g.label === "System");
  assert.deepEqual(system?.items.map((i) => i.id), ["appearance", "general", "notifications"]);
  assert.equal(resolveSection("notifications"), "notifications");
  assert.equal(resolveSection("general"), "general");
});

test("old links for updates and diagnostics open General", () => {
  assert.equal(resolveSection("updates"), "general");
  assert.equal(resolveSection("diagnostics"), "general");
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

test("search ignores case and matches part of a label", () => {
  const found = filterSettings("PRIV");
  assert.deepEqual(found.flatMap((g) => g.items.map((i) => i.id)), ["data"]);
});

test("a search that matches nothing returns no groups", () => {
  assert.deepEqual(filterSettings("zzzz"), []);
});

test("an empty search finds nothing, and a search finds the tab that holds the setting", () => {
  assert.deepEqual(searchSettings("  ", plain), []);
  const found = searchSettings("api key", plain);
  assert.ok(found.some((h) => h.section === "models" && h.tab === "add")); // the sources are part of Add models now
});

test("a section is listed once: its own entry is dropped when one of its tabs matches", () => {
  const found = searchSettings("remote", plain);
  assert.ok(found.some((h) => h.section === "remote" && h.tab === "mode"));
  assert.equal(found.filter((h) => h.section === "remote" && !h.tab).length, 0);
});

test("a search also matches the translation the page shows", () => {
  const zh = (s: string) => (s === "Model selection" ? "模型选择" : s);
  const found = searchSettings("模型选择", zh);
  assert.deepEqual(found.map((h) => `${h.section}:${h.tab}`), ["models:installed"]);
});

test("proactive settings are not exposed in navigation", () => {
  assert.ok(!ids().includes("proactive"));
  assert.equal(resolveSection("proactive"), null);
});

test("the network rules, the protocols, R, the answer checks and the version history can be found by their words", () => {
  const where = (query: string) => searchSettings(query, plain).map((h) => `${h.section}:${h.tab ?? ""}`);
  assert.ok(where("allowlist").includes("network:"), "allowlist");
  assert.ok(where("curl").includes("network:"), "curl");
  assert.ok(where("anthropic").includes("models:add"), "anthropic");
  assert.ok(where("protocol").includes("models:add"), "protocol");
  assert.ok(where("rscript").includes("runtime:r"), "rscript");
  assert.ok(where("doi").includes("agent:review"), "doi");
  assert.ok(where("p-value").includes("agent:review"), "p-value");
  assert.ok(where("version history").includes("data:stored"), "version history");
});
