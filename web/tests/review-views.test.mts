import { test } from "node:test";
import assert from "node:assert/strict";
import { columnName, isSpreadsheet, mergeSpans } from "../src/lib/sheet-grid.ts";
import { lineBoxes, nearestWord, wordsText, type Word } from "../src/lib/pdf-select.ts";
import { picked, visibleText } from "../src/lib/word-selection.ts";

test("spreadsheets are known by name, columns are lettered, and merged cells span the page they are on", () => {
  assert.equal(isSpreadsheet("a.XLSX"), true);
  assert.equal(isSpreadsheet("a.docx"), false);
  assert.deepEqual([0, 25, 26, 51, 52, 701, 702].map(columnName), ["A", "Z", "AA", "AZ", "BA", "ZZ", "AAA"]);
  const spans = mergeSpans([[498, 0, 501, 1], [3, 2, 3, 3]], 500, 500);
  assert.deepEqual(spans.get("500:0"), { rows: 2, cols: 2 });
  assert.equal(spans.get("501:1"), "covered");
  assert.equal(spans.get("3:2"), undefined);
});

const words: Word[] = [[10, 10, 40, 20, "The", 0], [45, 10, 90, 20, "overall", 0], [10, 30, 60, 40, "response", 1]];

test("a pointer picks the word it is on or the nearest one of its line, and a selection is boxed line by line", () => {
  assert.equal(nearestWord(words, 50, 15), 1);
  assert.equal(nearestWord(words, 300, 33), 2);
  assert.equal(nearestWord([], 1, 1), -1);
  assert.deepEqual(lineBoxes(words, 2, 0), [[10, 10, 90, 20], [10, 30, 60, 40]]);
  assert.equal(wordsText(words, 2, 1), "overall response");
});

type N = { nodeType: number; textContent: string; childNodes: N[]; parentNode: N | null; attrs: Record<string, string>; getAttribute: (k: string) => string | null };
const el = (attrs: Record<string, string>, ...childNodes: N[]): N => {
  const node: N = { nodeType: 1, textContent: childNodes.map((c) => c.textContent).join(""), childNodes, parentNode: null, attrs, getAttribute: (k) => (k in node.attrs ? node.attrs[k] : null) };
  for (const c of childNodes) c.parentNode = node;
  return node;
};
const text = (value: string): N => ({ nodeType: 3, textContent: value, childNodes: [], parentNode: null, attrs: {}, getAttribute: undefined as unknown as N["getAttribute"] });

test("a selection in a Word paragraph is counted without the deleted words", () => {
  const first = text("总缓解率");
  const gone = text("（旧）");
  const after = text("为 30.4%");
  const p = el({ "data-p": "3" }, el({}, first), el({ "data-del": "" }, gone), el({}, after));
  const other = el({ "data-p": "4" }, el({}, text("下一段")));
  assert.equal(visibleText(p), "总缓解率为 30.4%");
  assert.deepEqual(picked({ startContainer: after, startOffset: 2, endContainer: after, endOffset: 7, collapsed: false }), { para: 3, start: 6, quote: "30.4%" });
  assert.deepEqual(picked({ startContainer: first, startOffset: 2, endContainer: after, endOffset: 1, collapsed: false }), { para: 3, start: 2, quote: "解率为" });
  assert.equal(picked({ startContainer: first, startOffset: 0, endContainer: other.childNodes[0].childNodes[0], endOffset: 1, collapsed: false }), "several");
  assert.equal(picked({ startContainer: gone, startOffset: 0, endContainer: gone, endOffset: 3, collapsed: false }), null);
  assert.equal(picked({ startContainer: first, startOffset: 1, endContainer: first, endOffset: 1, collapsed: true }), null);
});
