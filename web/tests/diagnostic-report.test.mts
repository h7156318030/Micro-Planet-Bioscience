// The diagnostic report that users paste into a bug report (run: npm test in web/).
import { test } from "node:test";
import assert from "node:assert/strict";
import { buildReport, redact } from "../src/lib/diagnostic-report.ts";

test("an OpenRouter-style key is redacted and nothing after it leaks", () => {
  const out = redact("Api Key: sk-or-v1-c4f2a9b8e7d6c5b4a3f2e1d0c9b8a7f6e5d4c3b2a1");
  assert.equal(out, "Api Key: [redacted]");
  assert.ok(!out.includes("c4f2a9"));
});

test("key-named settings lines keep the name and lose the value", () => {
  assert.equal(redact("token = abc123secret"), "token = [redacted]");
  assert.equal(redact("password: hunter2"), "password: [redacted]");
});

test("ordinary text is unchanged", () => {
  const text = "Model: gpt-6-luna; Python packages: pandas, numpy";
  assert.equal(redact(text), text);
});

test("the report has version, overall status, checks and only the last log lines", () => {
  const logLines = Array.from({ length: 100 }, (_, i) => `line ${i}`);
  const report = buildReport({
    version: "2026.11.06.2",
    overall: "warn",
    checks: [
      { label: "Model", status: "ok", detail: "A model is ready to answer." },
      { label: "R", status: "warn", detail: "Not installed.", fix: "Install R." },
    ],
    logName: "backend.log",
    logLines,
    when: new Date("2026-11-14T00:00:00Z"),
  });
  assert.match(report, /Version: 2026\.11\.06\.2/);
  assert.match(report, /Overall: warn/);
  assert.match(report, /- \[warn\] R: Not installed\. \(fix: Install R\.\)/);
  assert.ok(report.includes("line 99"));
  assert.ok(!report.includes("line 30\n"), "only the last 60 lines are included");
});

test("a key that appears in the log is redacted in the report", () => {
  const report = buildReport({
    version: "v",
    overall: "ok",
    checks: [],
    logLines: ["Api Key: sk-or-v1-zzzzzzzzzzzzzzzzzzzz"],
  });
  assert.ok(!report.includes("zzzzzzzz"));
});
