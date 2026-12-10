// The settings a task ran under, as lines for the page. Run: npm test in web/.
import { test } from "node:test";
import assert from "node:assert/strict";
import { endRows, packageLines, summaryRows } from "../src/lib/run-settings.ts";

const recipe = {
  created_text: "2026-11-21 10:00:00",
  model: { name: "gpt-6-luna", effort: "high", kind: "chat endpoint", host: "api.example.test", protocol: "chat" },
  task: { tools_off: ["web_search"] },
  permissions: { action_tier: "auto", network: { mode: "strict", hosts: ["data.lab.example"] }, answer_checks: { verify: true } },
  instructions: { sha256: "0123456789abcdef0123", chars: 5012 },
  environment: { app_version: "2026.11.06.2", python: "3.12.3", r: "R scripting front-end version 4.6.1", packages: { scipy: "1.14.0", numpy: "2.1.0" } },
} as never;

test("the summary lists when, which model, how it was reached, what was allowed and what it ran on", () => {
  const rows = summaryRows(recipe);
  const by = Object.fromEntries(rows.map((r) => [r.label, r]));
  assert.equal(by["Recorded"].value, "2026-11-21 10:00:00");
  assert.equal(by["Model"].value, "gpt-6-luna · high");
  assert.equal(by["Reached through"].value, "chat endpoint · api.example.test · chat");
  assert.deepEqual(by["Action tier"], { label: "Action tier", value: "Automatic", translate: true });
  assert.equal(by["Network rules"].value, "Strict");
  assert.equal(by["Hosts you added"].value, "data.lab.example");
  assert.equal(by["Answer checks"].value, "On");
  assert.equal(by["Tools switched off"].value, "web_search");
  assert.equal(by["Program"].value, "Micro-Planet Bioscience 2026.11.06.2 · Python 3.12.3 · R scripting front-end version 4.6.1");
  assert.equal(by["Instructions"].value, "0123456789ab · 5012 characters");
});

test("with the network unlimited, no host line is shown, and an empty tool list adds none", () => {
  const open = { ...(recipe as object), permissions: { action_tier: "full", network: { mode: "off", hosts: [] }, answer_checks: { verify: false } }, task: { tools_off: [] } } as never;
  const labels = summaryRows(open).map((r) => r.label);
  assert.ok(!labels.includes("Hosts you added"));
  assert.ok(!labels.includes("Tools switched off"));
  assert.equal(summaryRows(open).find((r) => r.label === "Answer checks")?.value, "Off");
});

test("package versions come sorted by name", () => {
  assert.deepEqual(packageLines(recipe), ["numpy 2.1.0", "scipy 1.14.0"]);
});

test("the end of a task gives counts, and nothing before it ends", () => {
  assert.deepEqual(endRows(null), []);
  const rows = endRows({ steps: 7, receipts: 9, files: ["a.csv", "b.png"], verification_problems: ["x"] } as never);
  assert.deepEqual(rows.map((r) => [r.label, r.value]), [["Steps", "7"], ["Tool calls", "9"], ["Files made", "2"], ["Problems the checks left", "1"]]);
});
