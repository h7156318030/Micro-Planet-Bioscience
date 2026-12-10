/** How a page of spreadsheet rows is laid out as a grid: column letters, merged cells and the cells they cover. */

export type SheetCell = string | [string, number];
export type SheetStyle = { b?: 1; i?: 1; a?: "l" | "c" | "r"; w?: 1; bg?: string; fc?: string };

export const isSpreadsheet = (name: string) => /\.(xlsx|xlsm|xls|csv|tsv)$/i.test(name);

/** A, B, ..., Z, AA, AB ... for the column at this index (0 = A). */
export function columnName(index: number): string {
  let n = index + 1;
  let out = "";
  while (n > 0) {
    const r = (n - 1) % 26;
    out = String.fromCharCode(65 + r) + out;
    n = Math.floor((n - 1) / 26);
  }
  return out;
}

export const cellText = (cell: SheetCell | undefined) => (cell === undefined ? "" : Array.isArray(cell) ? cell[0] : cell);
export const cellStyle = (cell: SheetCell | undefined, styles: SheetStyle[]) => (Array.isArray(cell) ? styles[cell[1]] : undefined);

export type Span = { rows: number; cols: number } | "covered";

/**
 * The merged cells of a page, by "row:column" in the sheet's own numbers: the top-left cell on the page spans, the others are covered. A merge that began on an
 * earlier page spans from the page's first row.
 */
export function mergeSpans(merges: number[][], start: number, length: number): Map<string, Span> {
  const out = new Map<string, Span>();
  const end = start + length - 1;
  for (const [r1, c1, r2, c2] of merges) {
    const top = Math.max(r1, start);
    const bottom = Math.min(r2, end);
    if (bottom < top) continue;
    for (let r = top; r <= bottom; r++) for (let c = c1; c <= c2; c++) out.set(`${r}:${c}`, "covered");
    out.set(`${top}:${c1}`, { rows: bottom - top + 1, cols: c2 - c1 + 1 });
  }
  return out;
}
