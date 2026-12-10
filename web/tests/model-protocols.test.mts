// The protocol of each model endpoint, as the provider list edits it. Run: npm test in web/.
import { test } from "node:test";
import assert from "node:assert/strict";
import { hostOf, protocolFor, PROTOCOLS, sharedHosts, suggestionFor, withProtocol } from "../src/lib/model-protocols.ts";

test("the host comes from a base address, with or without a scheme", () => {
  assert.equal(hostOf("https://API.Anthropic.com/v1"), "api.anthropic.com");
  assert.equal(hostOf("api.deepseek.com/v1"), "api.deepseek.com");
  assert.equal(hostOf("http://localhost:11434/v1"), "localhost");
  assert.equal(hostOf(""), "");
  assert.equal(hostOf("http://"), "");
});

test("a host that is not listed uses chat completions", () => {
  assert.equal(protocolFor({}, "https://api.deepseek.com/v1"), "chat");
  assert.equal(protocolFor({ "api.anthropic.com": "messages" }, "https://api.anthropic.com/v1"), "messages");
});

test("setting a protocol keeps the others, and chat is removed rather than stored", () => {
  const start = { "api.anthropic.com": "messages" } as const;
  const both = withProtocol({ ...start }, "https://api.openai.com/v1", "responses");
  assert.deepEqual(both, { "api.anthropic.com": "messages", "api.openai.com": "responses" });
  assert.deepEqual(withProtocol(both, "https://api.openai.com/v1", "chat"), { "api.anthropic.com": "messages" });
});

test("the input mapping is not changed in place", () => {
  const start = { "a.test": "messages" } as const;
  const copy = { ...start };
  withProtocol(copy, "https://b.test", "responses");
  assert.deepEqual(copy, start);
});

test("an address that is not a host changes nothing", () => {
  assert.deepEqual(withProtocol({ "a.test": "messages" }, "", "responses"), { "a.test": "messages" });
});

test("the suggestion is offered only while it is not the protocol in use", () => {
  const suggested = { "api.anthropic.com": "messages" } as const;
  assert.equal(suggestionFor(suggested, {}, "https://api.anthropic.com/v1"), "messages");
  assert.equal(suggestionFor(suggested, { "api.anthropic.com": "messages" }, "https://api.anthropic.com/v1"), null);
  assert.equal(suggestionFor(suggested, {}, "https://api.deepseek.com/v1"), null);
});

test("two providers on one host are reported as sharing a choice", () => {
  const shared = sharedHosts(["https://api.openai.com/v1", "https://api.deepseek.com/v1", "https://api.openai.com/v1/other"]);
  assert.deepEqual([...shared], ["api.openai.com"]);
});

test("the three protocols are listed with chat first", () => {
  assert.deepEqual(PROTOCOLS.map((p) => p.id), ["chat", "messages", "responses"]);
});
