/** Kinds, filtering, sorting and totals for the Files page. Pure, so web/tests can check them. */

export type FileClass = "image" | "table" | "document" | "code" | "other";
export const FILE_CLASSES: FileClass[] = ["image", "table", "document", "code", "other"];

const EXT: Record<FileClass, string[]> = {
  image: ["png", "jpg", "jpeg", "gif", "svg", "webp", "bmp", "tif", "tiff"],
  table: ["csv", "tsv", "xlsx", "xls", "parquet", "h5ad", "json"],
  document: ["pdf", "doc", "docx", "ppt", "pptx", "md", "txt", "html", "htm", "rtf", "tex"],
  code: ["py", "r", "ipynb", "js", "ts", "sh", "ps1", "nf", "sql", "yaml", "yml", "toml"],
  other: [],
};

export function extension(name: string): string {
  const dot = name.lastIndexOf(".");
  return dot > 0 ? name.slice(dot + 1).toLowerCase() : "";
}

/** The kind of a file, from its extension: what the filter chips on the page group by. */
export function classOf(name: string): FileClass {
  const ext = extension(name);
  for (const c of FILE_CLASSES) if (EXT[c].includes(ext)) return c;
  return "other";
}

export type FileRow = { name: string; size?: number | null; time?: number | null };

export type FileSort = "new" | "name" | "size";

export function filterFiles<T extends FileRow>(rows: T[], cls: FileClass | "", query: string, extra: (r: T) => string = () => ""): T[] {
  const words = query.toLowerCase().split(/\s+/).filter(Boolean);
  return rows.filter((r) => {
    if (cls && classOf(r.name) !== cls) return false;
    if (!words.length) return true;
    const hay = `${r.name} ${extra(r)}`.toLowerCase();
    return words.every((w) => hay.includes(w));
  });
}

/** A sorted copy: newest first, by name (numbers read as numbers), or largest first. */
export function sortFiles<T extends FileRow>(rows: T[], by: FileSort): T[] {
  const copy = [...rows];
  if (by === "name") return copy.sort((a, b) => a.name.localeCompare(b.name, undefined, { sensitivity: "base", numeric: true }));
  if (by === "size") return copy.sort((a, b) => (b.size ?? 0) - (a.size ?? 0));
  return copy.sort((a, b) => (b.time ?? 0) - (a.time ?? 0));
}

/** How many files of each kind, for the counts on the filter chips. */
export function countByClass(rows: FileRow[]): Record<FileClass, number> {
  const out: Record<FileClass, number> = { image: 0, table: 0, document: 0, code: 0, other: 0 };
  for (const r of rows) out[classOf(r.name)] += 1;
  return out;
}

export function totalSize(rows: FileRow[]): number {
  return rows.reduce((n, r) => n + (r.size ?? 0), 0);
}
