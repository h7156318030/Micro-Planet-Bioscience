/** How a file can be looked at without leaving the page, by its name. Pure, so web/tests can check it. */
export type PreviewKind = "image" | "pdf" | "video" | "office" | "html" | "text" | "table";

const IMAGE = new Set(["png", "jpg", "jpeg", "gif", "webp", "svg", "bmp"]);
const VIDEO = new Set(["mp4", "webm", "mov", "m4v"]);
// Word, PowerPoint and Excel (and their open-format and older cousins): drawn as pages (LibreOffice makes a PDF), or shown as text where it is not installed
const OFFICE = new Set(["docx", "doc", "docm", "odt", "rtf", "pptx", "ppt", "pptm", "odp", "xlsx", "xls", "xlsm", "ods"]);
const HTML = new Set(["html", "htm"]);
const TABLE = new Set(["csv", "tsv"]);
const TEXT = new Set(["md", "txt", "json", "log", "yaml", "yml", "xml", "py", "r", "js", "ts", "sh", "bat", "ini", "toml", "srt", "vtt", "fasta", "fa", "gb", "gff", "bed", "smi"]);

export function extensionOf(name: string): string {
  const i = name.lastIndexOf(".");
  return i < 0 ? "" : name.slice(i + 1).toLowerCase();
}

/** The file to move to from `index` in a list of previewable files: `step` +1 is the next, -1 the previous; null at either end (the preview stays where it is). */
export function neighbour(length: number, index: number, step: 1 | -1): number | null {
  if (length <= 0 || index < 0) return null;
  const next = index + step;
  return next >= 0 && next < length ? next : null;
}

/** The way a file is shown, or null when it can only be downloaded or opened with a program. */
export function previewKind(name: string): PreviewKind | null {
  const ext = extensionOf(name);
  if (IMAGE.has(ext)) return "image";
  if (ext === "pdf") return "pdf";
  if (VIDEO.has(ext)) return "video";
  if (OFFICE.has(ext)) return "office";
  if (HTML.has(ext)) return "html";
  if (TABLE.has(ext)) return "table";
  if (TEXT.has(ext)) return "text";
  return null;
}
