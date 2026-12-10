// Adding several websites at once: one per line, an address or a host, then an optional name (run: npm test in web/).
import { test } from "node:test";
import assert from "node:assert/strict";
import { parseSiteLines } from "../src/lib/site-lines.ts";

test("an address or a host per line, with the name after it", () => {
  assert.deepEqual(parseSiteLines("https://www.fda.gov FDA\nema.europa.eu, EMA\npubmed.ncbi.nlm.nih.gov"), [
    { url: "https://www.fda.gov", title: "FDA" },
    { url: "https://ema.europa.eu", title: "EMA" },
    { url: "https://pubmed.ncbi.nlm.nih.gov", title: "pubmed.ncbi.nlm.nih.gov" },
  ]);
});

test("blank lines, comments, repeats and things that are not addresses are skipped", () => {
  assert.deepEqual(parseSiteLines("\n# regulators\n\nhttps://a.org\nhttps://a.org\nnotanaddress\n  \n"), [{ url: "https://a.org", title: "a.org" }]);
});

test("a Windows line ending and a trailing comma or semicolon are handled", () => {
  assert.deepEqual(parseSiteLines("a.org;\r\nb.org,\r\n"), [
    { url: "https://a.org", title: "a.org" },
    { url: "https://b.org", title: "b.org" },
  ]);
});

test("a name may hold spaces", () => {
  assert.deepEqual(parseSiteLines("https://clinicaltrials.gov ClinicalTrials.gov registry"), [{ url: "https://clinicaltrials.gov", title: "ClinicalTrials.gov registry" }]);
});
