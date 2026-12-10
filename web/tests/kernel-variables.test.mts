// What the Python and R sessions hold, as the Variables tab shows it. Run: npm test in web/.
import { test } from "node:test";
import assert from "node:assert/strict";
import { codeLanguageLabel, emptyMessage, sizeText, sortedRows, total } from "../src/lib/kernel-variables.ts";

const data = (over: Record<string, unknown> = {}) =>
  ({ python: [], r: [], r_available: true, running: { python: true, r: true }, ...over }) as never;

test("code languages are named as people write them", () => {
  assert.equal(codeLanguageLabel("r"), "R");
  assert.equal(codeLanguageLabel("R"), "R");
  assert.equal(codeLanguageLabel("python"), "Python");
  assert.equal(codeLanguageLabel("bash"), "Bash");
  assert.equal(codeLanguageLabel("julia"), "julia");
});

test("with no R on the computer the R side says so, whatever else is true", () => {
  assert.match(emptyMessage("r", data({ r_available: false, running: { python: true, r: false } })), /R is not installed/);
});

test("a session that is not running says when it starts", () => {
  assert.match(emptyMessage("r", data({ running: { python: true, r: false } })), /No R session is running/);
  assert.match(emptyMessage("python", data({ running: { python: false, r: false } })), /No Python session is running/);
});

test("a running session with nothing in it says so", () => {
  assert.match(emptyMessage("python", data()), /holds no variables yet/);
});

test("variables are sorted by name without changing the input", () => {
  const rows = [{ name: "b", type: "int", size: "" }, { name: "a", type: "list", size: "3" }];
  assert.deepEqual(sortedRows(rows).map((r) => r.name), ["a", "b"]);
  assert.deepEqual(rows.map((r) => r.name), ["b", "a"]);
});

test("a variable with no size shows a dash", () => {
  assert.equal(sizeText({ name: "x", type: "int", size: "" }), "—");
  assert.equal(sizeText({ name: "df", type: "DataFrame", size: "120x5" }), "120x5");
});

test("the total counts both sessions", () => {
  assert.equal(total(data({ python: [{}, {}], r: [{}] })), 3);
});
