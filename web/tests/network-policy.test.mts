// The network rules as the page edits them. Run: npm test in web/.
import { test } from "node:test";
import assert from "node:assert/strict";
import { addHost, changed, cleanHost, hostsText, modeChoices, parseHosts, suggestions } from "../src/lib/network-policy.ts";

test("an address, a name with a port and a name with capitals all become a plain host", () => {
  assert.equal(cleanHost("https://Data.Lab.Example:8443/path?q=1"), "data.lab.example");
  assert.equal(cleanHost("data.lab.example:22"), "data.lab.example");
  assert.equal(cleanHost("  EXAMPLE.org.  "), "example.org");
  assert.equal(cleanHost("user@host.example"), "host.example");
  assert.equal(cleanHost(""), "");
});

test("hosts are read from lines, commas and spaces, once each, and what is not a host is listed apart", () => {
  const r = parseHosts("a.example, b.example\nhttps://a.example/x  c.example d!e\n\n-nope");
  assert.deepEqual(r.hosts, ["a.example", "b.example", "c.example"]);
  assert.deepEqual(r.bad, ["d!e", "-nope"]);
});

test("an empty box is no hosts and no errors", () => {
  assert.deepEqual(parseHosts("  \n "), { hosts: [], bad: [] });
});

test("hosts are shown one per line", () => {
  assert.equal(hostsText(["a.example", "b.example"]), "a.example\nb.example");
  assert.equal(hostsText([]), "");
});

test("adding a host skips one that is there and one that is empty", () => {
  assert.deepEqual(addHost(["a.example"], "B.example"), ["a.example", "b.example"]);
  assert.deepEqual(addHost(["a.example"], "https://a.example/"), ["a.example"]);
  assert.deepEqual(addHost(["a.example"], "  "), ["a.example"]);
});

test("the draft differs when the mode or the hosts differ, and the order of hosts does not matter", () => {
  const saved = { mode: "strict" as const, hosts: ["a.example", "b.example"] };
  assert.equal(changed(saved, { mode: "strict", hosts: ["b.example", "a.example"] }), false);
  assert.equal(changed(saved, { mode: "allowlist", hosts: ["a.example", "b.example"] }), true);
  assert.equal(changed(saved, { mode: "strict", hosts: ["a.example"] }), true);
});

test("the three modes come in order with the built-in count for the allowlist", () => {
  const modes = modeChoices(48);
  assert.deepEqual(modes.map((m) => m.id), ["off", "allowlist", "strict"]);
  assert.deepEqual(modes[1].vars, { n: 48 });
});

test("refused hosts are offered once each, and not when they are already on the list", () => {
  const blocked = [{ host: "x.example" }, { host: "y.example" }, { host: "x.example" }, { host: "a.example" }];
  assert.deepEqual(suggestions(blocked, ["a.example"]), ["x.example", "y.example"]);
});
