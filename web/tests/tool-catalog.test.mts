// The tool catalogue. Run: npm test in web/.
import { test } from "node:test";
import assert from "node:assert/strict";
import { argumentRows, isUsable, statusLabel } from "../src/lib/tool-catalog.ts";

test("a status is put in words, and an unknown one is left as it is", () => {
  assert.equal(statusLabel("available"), "Ready");
  assert.equal(statusLabel("missing-deps"), "A package is missing");
  assert.equal(statusLabel("conditional"), "Needs a key or setup");
  assert.equal(statusLabel("odd"), "odd");
});

test("only tools that cannot run here are unusable", () => {
  assert.equal(isUsable("available"), true);
  assert.equal(isUsable("restricted"), false);
  assert.equal(isUsable("missing-deps"), false);
  assert.equal(isUsable("not-found"), false);
});

test("arguments become rows, required first, with types and defaults", () => {
  const rows = argumentRows({
    arguments: {
      properties: {
        limit: { type: "integer", default: 10 },
        query: { type: "string" },
        kinds: { type: ["string", "array"] },
        any: { anyOf: [{ type: "string" }, { type: "number" }], default: "x" },
        bare: {},
      },
      required: ["query"],
    },
  });
  assert.deepEqual(rows.map((r) => r.name), ["query", "limit", "kinds", "any", "bare"]);
  assert.equal(rows[0].required, true);
  assert.equal(rows[1].default, "10");
  assert.equal(rows[2].type, "string | array");
  assert.equal(rows[3].type, "string | number");
  assert.equal(rows[3].default, "x");
  assert.equal(rows[4].type, "any");
});

test("a schema with no arguments gives no rows", () => {
  assert.deepEqual(argumentRows({ arguments: { properties: {}, required: [] } }), []);
});
