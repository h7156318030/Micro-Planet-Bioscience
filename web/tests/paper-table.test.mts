import { test } from "node:test";
import assert from "node:assert/strict";
import { facets, filterPapers, firstAuthorKey, mergeTags, nextSelection, NO_FILTERS, sortPapers, type PaperRowData } from "../src/lib/paper-table.ts";

const row = (id: string, over: Partial<PaperRowData> = {}): PaperRowData => ({
  id, title: id, authors: "", journal: "", year: "", status: "to_read", tags: [], rating: 0, added: 0, has_pdf: false, has_text: false, ...over,
});

test("the first author's family name is read from PubMed and Crossref spellings", () => {
  assert.equal(firstAuthorKey("Smith JA, Lee K"), "smith");
  assert.equal(firstAuthorKey("J Smith, K Lee"), "smith");
  assert.equal(firstAuthorKey("The Consortium"), "consortium");
  assert.equal(firstAuthorKey(""), "");
});

test("sorting by year puts papers without a year last in both directions", () => {
  const rows = [row("a", { year: "2020" }), row("b"), row("c", { year: "2024" })];
  assert.deepEqual(sortPapers(rows, "year", "asc").map((r) => r.id), ["a", "c", "b"]);
  assert.deepEqual(sortPapers(rows, "year", "desc").map((r) => r.id), ["c", "a", "b"]);
});

test("sorting is stable and does not change the input", () => {
  const rows = [row("a", { journal: "Cell" }), row("b", { journal: "Cell" }), row("c", { journal: "Blood" })];
  assert.deepEqual(sortPapers(rows, "journal", "asc").map((r) => r.id), ["c", "a", "b"]);
  assert.deepEqual(rows.map((r) => r.id), ["a", "b", "c"]);
});

test("title sort ignores case and reads numbers as numbers", () => {
  const rows = [row("x", { title: "Study 10" }), row("y", { title: "study 2" }), row("z", { title: "Alpha" })];
  assert.deepEqual(sortPapers(rows, "title", "asc").map((r) => r.title), ["Alpha", "study 2", "Study 10"]);
});

test("status sort puts what is being read first", () => {
  const rows = [row("a", { status: "done" }), row("b", { status: "to_read" }), row("c", { status: "reading" })];
  assert.deepEqual(sortPapers(rows, "status", "asc").map((r) => r.id), ["c", "b", "a"]);
});

test("filters combine, and a paper with saved article text counts as having full text", () => {
  const rows = [
    row("a", { tags: ["tLNP"], year: "2024", rating: 5, has_pdf: true }),
    row("b", { tags: ["tLNP"], year: "2023", rating: 2, has_text: true }),
    row("c", { tags: ["other"], year: "2024" }),
  ];
  assert.deepEqual(filterPapers(rows, { ...NO_FILTERS, tag: "tLNP" }).map((r) => r.id), ["a", "b"]);
  assert.deepEqual(filterPapers(rows, { ...NO_FILTERS, tag: "tLNP", year: "2024" }).map((r) => r.id), ["a"]);
  assert.deepEqual(filterPapers(rows, { ...NO_FILTERS, pdfOnly: true }).map((r) => r.id), ["a", "b"]);
  assert.deepEqual(filterPapers(rows, { ...NO_FILTERS, minRating: 3 }).map((r) => r.id), ["a"]);
});

test("facets count tags and journals, and list years newest first", () => {
  const f = facets([row("a", { tags: ["x", "y"], year: "2020", journal: "Cell" }), row("b", { tags: ["x"], year: "2024", journal: "Cell" }), row("c", { journal: "" })]);
  assert.deepEqual(f.tags, [{ value: "x", count: 2 }, { value: "y", count: 1 }]);
  assert.deepEqual(f.years.map((y) => y.value), ["2024", "2020"]);
  assert.deepEqual(f.journals, [{ value: "Cell", count: 2 }]);
});

test("merging tags keeps the old ones, adds the new and drops repeats", () => {
  assert.equal(mergeTags(["a", "b"], "b, c；d"), "a,b,c,d");
  assert.equal(mergeTags([], "  "), "");
});

test("selection: a click selects one, ctrl toggles, shift takes the range", () => {
  const order = ["a", "b", "c", "d", "e"];
  assert.deepEqual([...nextSelection(order, new Set(["a"]), "a", "c", { ctrl: false, shift: false })], ["c"]);
  assert.deepEqual([...nextSelection(order, new Set(["a"]), "a", "c", { ctrl: true, shift: false })].sort(), ["a", "c"]);
  assert.deepEqual([...nextSelection(order, new Set(["a", "c"]), "a", "c", { ctrl: true, shift: false })], ["a"]);
  assert.deepEqual([...nextSelection(order, new Set(["b"]), "b", "d", { ctrl: false, shift: true })], ["b", "c", "d"]);
  assert.deepEqual([...nextSelection(order, new Set(["d"]), "d", "b", { ctrl: false, shift: true })], ["b", "c", "d"]);
});

test("sorting by author uses the stored family name, so a particle does not decide the place", () => {
  const rows = [
    row("a", { authors: "M van den Bovenkamp", author_list: [{ family: "Bovenkamp", literal: "" }] }),
    row("b", { authors: "Z Adams", author_list: [{ family: "Adams", literal: "" }] }),
    row("c", { authors: "K Le Blanc", author_list: [{ family: "Le Blanc", literal: "" }] }),
  ];
  assert.deepEqual(sortPapers(rows, "authors", "asc").map((r) => r.id), ["b", "a", "c"]);
});
