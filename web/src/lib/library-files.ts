/** The files of a library folder, as the material panel shows them: split into a folder and a name, grouped by sub-folder, starred first, and
 *  the words of a search marked in a snippet. Pure, so web/tests can check them. */

export type MaterialFile = { rel: string; kind: string; size: number; mtime: number; starred?: boolean; note?: string; has_text?: boolean };

export const baseName = (rel: string): string => rel.slice(rel.lastIndexOf("/") + 1);
/** The folder inside the library, without a trailing slash; "" for a file at the top. */
export const dirName = (rel: string): string => (rel.includes("/") ? rel.slice(0, rel.lastIndexOf("/")) : "");

export type FileSort = "name" | "new" | "size";

export function sortMaterial<T extends MaterialFile>(rows: T[], by: FileSort): T[] {
  const copy = [...rows];
  const byName = (a: T, b: T) => baseName(a.rel).localeCompare(baseName(b.rel), undefined, { sensitivity: "base", numeric: true });
  if (by === "new") return copy.sort((a, b) => b.mtime - a.mtime || byName(a, b));
  if (by === "size") return copy.sort((a, b) => b.size - a.size || byName(a, b));
  return copy.sort(byName);
}

export type Group<T> = { dir: string; rows: T[] };

/** The files by the folder they sit in: the top level first, then the folders in name order. The order inside a group is kept. */
export function groupByFolder<T extends MaterialFile>(rows: T[]): Group<T>[] {
  const map = new Map<string, T[]>();
  for (const r of rows) {
    const d = dirName(r.rel);
    map.set(d, [...(map.get(d) ?? []), r]);
  }
  return [...map.entries()]
    .sort(([a], [b]) => (a === "" ? -1 : b === "" ? 1 : a.localeCompare(b, undefined, { sensitivity: "base", numeric: true })))
    .map(([dir, items]) => ({ dir, rows: items }));
}

/** The words of a query, as the server reads them: Latin words, numbers, and each run of Chinese characters as one. */
export function queryWords(query: string): string[] {
  return (query.toLowerCase().match(/[a-z0-9][a-z0-9_.\-]+|[一-鿿]+/g) ?? []).filter((w) => !["the", "and", "for", "with", "of", "in"].includes(w));
}

export type Piece = { text: string; hit: boolean };

/** The text cut into pieces, the words of the query marked. */
export function markWords(text: string, words: string[]): Piece[] {
  const useful = [...new Set(words.filter(Boolean))].sort((a, b) => b.length - a.length);
  if (!text || useful.length === 0) return [{ text, hit: false }];
  const lower = text.toLowerCase();
  const pieces: Piece[] = [];
  let at = 0;
  while (at < text.length) {
    let next = -1;
    let len = 0;
    for (const w of useful) {
      const i = lower.indexOf(w, at);
      if (i >= 0 && (next < 0 || i < next)) {
        next = i;
        len = w.length;
      }
    }
    if (next < 0) break;
    if (next > at) pieces.push({ text: text.slice(at, next), hit: false });
    pieces.push({ text: text.slice(next, next + len), hit: true });
    at = next + len;
  }
  if (at < text.length) pieces.push({ text: text.slice(at), hit: false });
  return pieces;
}

/** What a preview can show for a file, from its name: a PDF or image in a frame, text in a box, else only the details. */
export type PreviewKind = "pdf" | "image" | "text" | "none";
export function previewKind(rel: string): PreviewKind {
  const ext = rel.slice(rel.lastIndexOf(".") + 1).toLowerCase();
  if (ext === "pdf") return "pdf";
  if (["png", "jpg", "jpeg", "gif", "webp"].includes(ext)) return "image";
  if (["txt", "md", "csv", "tsv", "json", "html", "htm", "xml", "docx"].includes(ext)) return "text";
  return "none";
}
