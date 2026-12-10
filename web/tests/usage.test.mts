import { test } from "node:test";
import assert from "node:assert/strict";
import { tokenShort, usageSummary, usageTotals } from "../src/lib/usage.ts";

const labels = {
  requests: (n: number) => `${n} requests`,
  input: (t: string) => `${t} in`,
  output: (t: string) => `${t} out`,
};

test("token counts read in a short form", () => {
  assert.equal(tokenShort(0), "0");
  assert.equal(tokenShort(812), "812");
  assert.equal(tokenShort(1400), "1.4k");
  assert.equal(tokenShort(14300), "14k");
  assert.equal(tokenShort(2_460_000), "2.46M");
});

test("totals add every call's input and output, and count the requests", () => {
  const events = [
    { type: "code" },
    { type: "llm", model: "gpt-6-luna", input_tokens: 1000, output_tokens: 200 },
    { type: "llm", model: "gpt-6-luna", input_tokens: 3000, output_tokens: 50 },
    { type: "llm", model: "gpt-6-mini", input_tokens: null, output_tokens: null },
  ];
  assert.deepEqual(usageTotals(events), { requests: 3, input: 4000, output: 250, model: "gpt-6-mini" });
});

test("the summary line is the model, the requests and the tokens; nothing when there was no model call", () => {
  const events = [{ type: "llm", model: "gpt-6-luna", input_tokens: 14300, output_tokens: 812 }];
  assert.equal(usageSummary(events, labels), "gpt-6-luna · 1 requests · 14k in · 812 out");
  assert.equal(usageSummary([{ type: "code" }], labels), "");
});
