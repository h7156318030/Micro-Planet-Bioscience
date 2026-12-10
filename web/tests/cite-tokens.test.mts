// What names a source in an answer, where one ends and the next begins, and which mentions are one work (run: npm test in web/).
import { test } from "node:test";
import assert from "node:assert/strict";
import { DOI_RE, TOKEN_RE, URL_RE, mentionKey, pairIds, trimEnd } from "../src/lib/cite-tokens.ts";

const urls = (s: string) => (s.match(URL_RE) ?? []).map(trimEnd);
const dois = (s: string) => (s.match(DOI_RE) ?? []).map(trimEnd);

test("two addresses written with only a semicolon between them are two addresses", () => {
  assert.deepEqual(urls("https://pubmed.ncbi.nlm.nih.gov/43034827/;https://doi.org/10.1016/j.omton.2026.01.001"), [
    "https://pubmed.ncbi.nlm.nih.gov/43034827/",
    "https://doi.org/10.1016/j.omton.2026.01.001",
  ]);
  assert.deepEqual(urls("see https://a.org/x, https://b.org/y."), ["https://a.org/x", "https://b.org/y"]);
});

test("an address keeps a semicolon or comma that belongs to it", () => {
  assert.deepEqual(urls("https://example.org/a;jsessionid=1?x=1,2"), ["https://example.org/a;jsessionid=1?x=1,2"]);
});

test("two DOIs separated only by a semicolon or comma are two DOIs, and a DOI with a closing full stop loses the stop", () => {
  assert.deepEqual(dois("10.1016/j.omton.2026.01.001;10.1182/blood.2026012345"), ["10.1016/j.omton.2026.01.001", "10.1182/blood.2026012345"]);
  assert.deepEqual(dois("doi 10.1182/blood.2026012345."), ["10.1182/blood.2026012345"]);
});

test("a PubMed address and a doi.org address are the PMID and the DOI they carry", () => {
  assert.equal(mentionKey(undefined, undefined, "https://pubmed.ncbi.nlm.nih.gov/43034827/"), "pmid:43034827");
  assert.equal(mentionKey(undefined, undefined, "https://doi.org/10.1182/blood.2026012345"), "doi:10.1182/blood.2026012345");
  assert.equal(mentionKey(undefined, undefined, "https://example.org/a?utm_source=openai"), "url:https://example.org/a");
});

test("a PMID and a DOI side by side are one paper (the case in the CAR-T table)", () => {
  const { alias, doiOf } = pairIds("Molecular Therapy Oncology (2026); PubMed 43034827; doi.org/10.1016/j.omton.2026.01.001");
  // "PubMed 43034827" is not a PMID mention by itself; the address forms are
  assert.equal(alias.size, 0);
  assert.equal(doiOf.size, 0);
  const pair = pairIds("PMID 43034827; https://doi.org/10.1016/j.omton.2026.01.001");
  assert.equal(pair.alias.get("doi:10.1016/j.omton.2026.01.001"), "pmid:43034827");
  assert.equal(pair.doiOf.get("pmid:43034827"), "10.1016/j.omton.2026.01.001");
});

test("the DOI may come first, with a separator or emphasis between", () => {
  const { alias } = pairIds("**10.1182/blood.2026012345** / PMID: 43023553");
  assert.equal(alias.get("doi:10.1182/blood.2026012345"), "pmid:43023553");
});

test("mentions with words between them are different works, and a mention is in one pair at most", () => {
  assert.equal(pairIds("PMID 43034827 reports the same result as 10.1016/j.omton.2026.01.001").alias.size, 0);
  const three = pairIds("PMID 11111111; 10.1000/aaa; PMID 22222222");
  assert.equal(three.alias.size, 1);
  assert.equal(three.alias.get("doi:10.1000/aaa"), "pmid:11111111");
});

test("the token pattern finds a PMID, a DOI and an address in order", () => {
  const found = [..."PMID 1234567; 10.1000/xyz https://a.org/p".matchAll(TOKEN_RE)].map((m) => mentionKey(m[1], m[2], m[3]));
  assert.deepEqual(found, ["pmid:1234567", "doi:10.1000/xyz", "url:https://a.org/p"]);
});
