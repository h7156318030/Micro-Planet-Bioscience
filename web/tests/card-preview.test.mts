// What a file card shows inside it (run: npm test in web/).
import { test } from "node:test";
import assert from "node:assert/strict";
import { PREVIEW_MAX_BYTES, canPreview, htmlThumbDoc, previewOf, splitLine } from "../src/lib/card-preview.ts";

test("only small tables and text files get a preview", () => {
  assert.equal(canPreview({ name: "a.csv", size: 100 }), true);
  assert.equal(canPreview({ name: "a.md" }), true);
  assert.equal(canPreview({ name: "a.csv", size: PREVIEW_MAX_BYTES + 1 }), false);
  assert.equal(canPreview({ name: "a.png", size: 10 }), false);
  assert.equal(canPreview({ name: "noext", size: 10 }), false);
});

test("a quoted cell keeps its comma and a doubled quote becomes one quote", () => {
  assert.deepEqual(splitLine('a,"b,c","say ""hi"""', ","), ["a", "b,c", 'say "hi"']);
});

test("a table shows its first rows and columns and says how many columns and data rows it has", () => {
  const p = previewOf("n.csv", "id,value,note,x,y\n1,0.5,ok,1,2\n2,0.7,ok,1,2\n3,0.9,ok,1,2\n4,1.1,ok,1,2\n5,1.3,ok,1,2\n6,1.5,ok,1,2\n", 3, 3);
  assert.equal(p?.kind, "table");
  if (p?.kind === "table") {
    assert.equal(p.rows.length, 3);
    assert.deepEqual(p.rows[0], ["id", "value", "note"]);
    assert.equal(p.columns, 5);
    assert.equal(p.total, 6);
  }
});

test("a text file shows its first non-empty lines, shortened", () => {
  const p = previewOf("r.md", "\n# Title\n\nbody " + "x".repeat(100) + "\nlast", 2);
  assert.equal(p?.kind, "text");
  if (p?.kind === "text") {
    assert.equal(p.lines.length, 3);
    assert.equal(p.lines[0], "# Title");
    assert.ok(p.lines[1].endsWith("…"));
  }
});

test("a web page is shown in a frame that cannot reach the network or run scripts", () => {
  const p = previewOf("report.html", "<h1>Hi</h1>");
  assert.equal(p?.kind, "html");
  if (p?.kind === "html") {
    assert.ok(p.doc.startsWith("<meta http-equiv=\"Content-Security-Policy\""));
    assert.ok(p.doc.includes("default-src 'none'"));
    assert.ok(!p.doc.includes("script-src"));
    assert.ok(p.doc.endsWith("<h1>Hi</h1>"));
  }
  assert.ok(htmlThumbDoc("x").includes("img-src data:"));
  assert.equal(canPreview({ name: "a.html", size: 10 }), true);
  assert.equal(previewOf("a.htm", "  "), null);
});

test("an empty file or an unknown type has no preview", () => {
  assert.equal(previewOf("e.csv", "\n\n"), null);
  assert.equal(previewOf("e.md", "   \n"), null);
  assert.equal(previewOf("x.bin", "abc"), null);
});
