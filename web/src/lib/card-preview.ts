/** What a file card in the Files tab shows inside it (AIPOCH shows a table's first rows, a document's first lines). Pure, so web/tests can check it. */

export type CardPreview =
  | { kind: "table"; rows: string[][]; columns: number; total: number | null }
  | { kind: "text"; lines: string[] }
  /** A web page, ready for a sandboxed frame: see `htmlThumbDoc`. */
  | { kind: "html"; doc: string };

const TABLE_EXT = new Set(["csv", "tsv"]);
const HTML_EXT = new Set(["html", "htm"]);
const TEXT_EXT = new Set(["md", "txt", "json", "py", "r", "log", "yaml", "yml", "xml", "tex", "bib"]);
/** Files above this size get a type label instead of a preview (the whole file would have to be fetched). */
export const PREVIEW_MAX_BYTES = 200 * 1024;

export function extOf(name: string): string {
  const dot = name.lastIndexOf(".");
  return dot > 0 ? name.slice(dot + 1).toLowerCase() : "";
}

/** True when a card can show the inside of this file: a small table or text file. */
export function canPreview(file: { name: string; size?: number }): boolean {
  const ext = extOf(file.name);
  if (!TABLE_EXT.has(ext) && !TEXT_EXT.has(ext) && !HTML_EXT.has(ext)) return false;
  return file.size === undefined || file.size <= PREVIEW_MAX_BYTES;
}

/** One line of a delimited file, split on the delimiter outside double quotes. */
export function splitLine(line: string, delimiter: string): string[] {
  const out: string[] = [];
  let cell = "";
  let quoted = false;
  for (let i = 0; i < line.length; i++) {
    const c = line[i];
    if (c === '"') {
      if (quoted && line[i + 1] === '"') {
        cell += '"';
        i++;
      } else quoted = !quoted;
    } else if (c === delimiter && !quoted) {
      out.push(cell);
      cell = "";
    } else cell += c;
  }
  out.push(cell);
  return out;
}

function clip(s: string, max: number): string {
  const t = s.trim();
  return t.length > max ? `${t.slice(0, max - 1)}…` : t;
}

/**
 * The page for a thumbnail frame. A policy at the top forbids every network request and every script, so a page the agent wrote
 * cannot load anything from the internet or run code just because its card scrolled into view; its own styles and inline pictures still show.
 */
export function htmlThumbDoc(html: string): string {
  const policy = '<meta http-equiv="Content-Security-Policy" content="default-src \'none\'; style-src \'unsafe-inline\'; img-src data:; font-src data:">';
  return policy + html;
}

/** The preview of a file's text: the first rows and columns of a table, or the first non-empty lines of a text file. Null when there is nothing to show. */
export function previewOf(name: string, text: string, maxRows = 5, maxCols = 4): CardPreview | null {
  const ext = extOf(name);
  const lines = text.replace(/\r\n/g, "\n").split("\n");
  if (TABLE_EXT.has(ext)) {
    const delimiter = ext === "tsv" ? "\t" : ",";
    const nonEmpty = lines.filter((l) => l.trim());
    if (!nonEmpty.length) return null;
    const rows = nonEmpty.slice(0, maxRows).map((l) => splitLine(l, delimiter).slice(0, maxCols).map((c) => clip(c, 14)));
    const columns = splitLine(nonEmpty[0], delimiter).length;
    // the row count is only known when the whole file was read; a header line is not counted as data
    return { kind: "table", rows, columns, total: nonEmpty.length - 1 };
  }
  if (HTML_EXT.has(ext)) return text.trim() ? { kind: "html", doc: htmlThumbDoc(text) } : null;
  if (TEXT_EXT.has(ext)) {
    const shown = lines.filter((l) => l.trim()).slice(0, maxRows + 1).map((l) => clip(l, 60));
    return shown.length ? { kind: "text", lines: shown } : null;
  }
  return null;
}
