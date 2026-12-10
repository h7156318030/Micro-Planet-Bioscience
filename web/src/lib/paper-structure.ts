// The structure of a paper's PDF as the library shows it. Pure functions, tested in web/tests/paper-structure.test.mts.

import type { PaperStructure } from "./api.ts";

/** One line on what was found, as an English source string with {holes} and the numbers for them. */
export function summaryParts(s: Pick<PaperStructure, "pages" | "tables" | "figures" | "sections">): { key: string; vars: Record<string, number> } {
  return { key: "Pages: {pages} · Tables: {tables} · Figures: {figures} · Headings: {sections}", vars: { pages: s.pages, tables: s.tables.length, figures: s.figures.length, sections: s.sections.length } };
}

/** A table as a header row and body rows. The first row is the header; a table of one row has none. */
export function splitTable(rows: string[][]): { header: string[] | null; body: string[][] } {
  if (rows.length < 2) return { header: null, body: rows };
  return { header: rows[0], body: rows.slice(1) };
}

/** The first `max` body rows, and how many were left out. Rows are padded to the widest row so the columns line up. */
export function clipRows(rows: string[][], max: number): { shown: string[][]; hidden: number } {
  const width = rows.reduce((w, r) => Math.max(w, r.length), 0);
  const pad = (r: string[]) => (r.length < width ? [...r, ...Array<string>(width - r.length).fill("")] : r);
  return { shown: rows.slice(0, max).map(pad), hidden: Math.max(rows.length - max, 0) };
}

/** The heading list with its indent: the top level at 0, the rest one step in. */
export function outline(sections: PaperStructure["sections"]): { title: string; page: number; indent: number }[] {
  const top = sections.length ? Math.min(...sections.map((s) => s.level)) : 1;
  return sections.map((s) => ({ title: s.title, page: s.page, indent: s.level > top ? 1 : 0 }));
}

/** The table's name for a list: "Table 2" with its caption, or a plain note when the caption was not found. */
export function tableTitle(t: { label: string; caption: string }): { label: string; caption: string } {
  return t.label ? { label: t.label, caption: t.caption } : { label: "", caption: "" };
}

/** A warning the page can show in its own words: the one for a scan is recognised, the others are shown as the server wrote them. */
export function warningKind(w: string): "scan" | "table-caption" | "other" {
  if (/no text layer/i.test(w)) return "scan";
  if (/no 'Table N' caption/i.test(w)) return "table-caption";
  return "other";
}
