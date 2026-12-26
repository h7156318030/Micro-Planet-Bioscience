// The checks on an answer as the page shows them. Run: npm test in web/.
import { test } from "node:test";
import assert from "node:assert/strict";
import { answerProblems, checkedLine, classify, countsByKind, problemList, splitAnswerNotes } from "../src/lib/checks.ts";

test("sentences are told apart by how the server starts them", () => {
  assert.equal(classify("DOI 10.9999/made.up.2020 does not exist in its registry."), "identifier");
  assert.equal(classify("PMID 12345678: the line says 2019, the record says 2013."), "identifier");
  assert.equal(classify("Methods: the run reported excluding 83 items before testing."), "methods");
  assert.equal(classify("“HR = 0.71 (95% CI 0.47-1.06), p = 0.01”: reported p = 0.01, recomputed p 0.0988; the recomputed p-value is on the other side of 0.05."), "statistic");
});

test("the Methods: prefix is not repeated under the Methods label", () => {
  const [p] = problemList(["Methods: say which package was missing."]);
  assert.equal(p.kind, "methods");
  assert.equal(p.text, "say which package was missing.");
});

test("a file problem keeps its file name and its sentence", () => {
  const [p] = problemList([{ file: "survival_results.docx", problem: "The Word file has only headings." }]);
  assert.deepEqual(p, { kind: "file", text: "The Word file has only headings.", file: "survival_results.docx" });
});

test("an answer's problems come out files first, then identifiers, statistics and methods", () => {
  const found = answerProblems({
    delivery: [{ file: "a.docx", problem: "empty" }],
    verification: ["Methods: m", "p-value sentence", "DOI 10.1/x does not exist"],
  });
  assert.deepEqual(found.map((p) => p.kind), ["file", "identifier", "statistic", "methods"]);
});

test("no checks means no problems", () => {
  assert.deepEqual(answerProblems(undefined), []);
  assert.deepEqual(problemList(undefined), []);
});

test("the notes the server appends are cut from the text, and only from the first marker on", () => {
  const text = "The groups differ.\n\nVerification found problems that were not resolved:\n- DOI 10.1/x does not exist.\n\nDelivery check failed: a.docx - empty This file is not complete.";
  const { body, notes } = splitAnswerNotes(text);
  assert.equal(body, "The groups differ.");
  assert.ok(notes.startsWith("Verification found problems"));
  assert.ok(notes.includes("Delivery check failed"));
});

test("a delivery note alone is cut too, and a text without notes is left whole", () => {
  assert.equal(splitAnswerNotes("Done.\n\nDelivery check failed: a.docx - empty This file is not complete.").body, "Done.");
  assert.deepEqual(splitAnswerNotes("Plain answer with the word Verification in it."), { body: "Plain answer with the word Verification in it.", notes: "" });
});

test("a note of another kind, ahead of the check notes, stays in the text", () => {
  const text = "Answer.\n\nNote: another model answered the rest.\n\nDelivery check failed: a.docx - x This file is not complete.";
  assert.equal(splitAnswerNotes(text).body, "Answer.\n\nNote: another model answered the rest.");
});

test("the line about what was looked at says what could not be reached", () => {
  assert.equal(checkedLine({ identifiers: 3, unchecked: 1, statistics: 2 }), "3 cited identifiers looked up, 1 could not be reached; 2 reported statistics recomputed");
  assert.equal(checkedLine({ identifiers: 2 }), "2 cited identifiers looked up");
  assert.equal(checkedLine({}), "");
  assert.equal(checkedLine(undefined), "");
});

test("counts by kind", () => {
  assert.deepEqual(countsByKind(problemList(["DOI x", "DOI y", "Methods: m"])), { identifier: 2, methods: 1 });
});

test("splitAnswerNotes strips duplicate Worth a second look block", () => {
  const text = "Summary line.\n\nWorth a second look:\n\n- PMID 27448564: the line says 2026, the record says 2016.";
  const { body, notes } = splitAnswerNotes(text);
  assert.equal(body, "Summary line.");
  assert.ok(notes.startsWith("Worth a second look:"));
});
