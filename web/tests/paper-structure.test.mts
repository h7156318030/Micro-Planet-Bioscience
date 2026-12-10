// The structure of a paper's PDF as the library shows it. Run: npm test in web/.
import { test } from "node:test";
import assert from "node:assert/strict";
import { clipRows, outline, splitTable, summaryParts, tableTitle, warningKind } from "../src/lib/paper-structure.ts";

test("the summary counts pages, tables, figures and headings", () => {
  const s = { pages: 9, tables: [{}, {}], figures: [{}], sections: [{}, {}, {}] } as never;
  assert.deepEqual(summaryParts(s).vars, { pages: 9, tables: 2, figures: 1, sections: 3 });
});

test("a table's first row is its header; a one-row table has none", () => {
  assert.deepEqual(splitTable([["Group", "N"], ["Treated", "120"]]), { header: ["Group", "N"], body: [["Treated", "120"]] });
  assert.deepEqual(splitTable([["only"]]), { header: null, body: [["only"]] });
  assert.deepEqual(splitTable([]), { header: null, body: [] });
});

test("rows are clipped, the rest counted, and short rows padded to the widest", () => {
  const rows = [["a", "b", "c"], ["d"], ["e", "f"], ["g"]];
  const r = clipRows(rows, 3);
  assert.equal(r.hidden, 1);
  assert.deepEqual(r.shown, [["a", "b", "c"], ["d", "", ""], ["e", "f", ""]]);
  assert.deepEqual(clipRows([["x"]], 12), { shown: [["x"]], hidden: 0 });
});

test("the outline puts the top level at the margin and the rest one step in", () => {
  const o = outline([{ title: "Title", level: 1, page: 1 }, { title: "Methods", level: 2, page: 2 }, { title: "Results", level: 2, page: 3 }]);
  assert.deepEqual(o.map((x) => x.indent), [0, 1, 1]);
  assert.deepEqual(outline([{ title: "Methods", level: 2, page: 2 }]).map((x) => x.indent), [0]);
  assert.deepEqual(outline([]), []);
});

test("a table without a caption has no label", () => {
  assert.deepEqual(tableTitle({ label: "", caption: "" }), { label: "", caption: "" });
  assert.deepEqual(tableTitle({ label: "Table 1", caption: "Survival." }), { label: "Table 1", caption: "Survival." });
});

test("the warnings the server writes are recognised", () => {
  assert.equal(warningKind("This PDF has no text layer (a scan?), so its structure cannot be read. It needs OCR first."), "scan");
  assert.equal(warningKind("Page 3: a table was found with no 'Table N' caption next to it."), "table-caption");
  assert.equal(warningKind("something else"), "other");
});
