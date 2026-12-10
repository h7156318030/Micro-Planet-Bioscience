/** Sorting, filtering and counting for the paper table (the library's EndNote-style list). Pure functions, no imports from the app. */

export type PaperRowData = {
  id: string;
  title: string;
  authors: string;
  /** The authors split into family name, given names…; sorting uses it when the paper has it. */
  author_list?: { family: string; literal: string }[];
  journal: string;
  year: string;
  status: string;
  tags: string[];
  rating: number;
  added: number;
  has_pdf: boolean;
  has_text: boolean;
};

export type SortKey = "added" | "title" | "authors" | "year" | "journal" | "rating" | "status";
export type SortDir = "asc" | "desc";

const STATUS_ORDER: Record<string, number> = { reading: 0, to_read: 1, done: 2 };

/** The family name of the first author, for sorting: "Smith JA, Lee K" gives "smith"; "J Smith, K Lee" gives "smith" too. */
export function firstAuthorKey(authors: string): string {
  const first = authors.replace(" and others", "").split(", ")[0]?.trim() ?? "";
  if (!first) return "";
  const parts = first.split(/\s+/);
  if (parts.length === 1) return parts[0].toLowerCase();
  const last = parts[parts.length - 1];
  // PubMed writes "Smith JA" (surname, then initials); Crossref writes "J Smith" (given names, then surname).
  const initials = last === last.toUpperCase() && last.length <= 3;
  return (initials ? parts.slice(0, -1).join(" ") : last).toLowerCase();
}

/** The authors as the table shows them: the first three, then "et al." */
export function authorLine(authors: string): string {
  const names = authors.replace(" and others", "").split(", ").filter(Boolean);
  if (names.length === 0) return "";
  return names.length > 3 ? `${names.slice(0, 3).join(", ")} et al.` : names.join(", ");
}

/** The sort key of a paper’s first author: the stored family name, else the one read from the text. */
function firstKey(r: PaperRowData): string {
  const first = r.author_list?.[0];
  return first ? (first.literal || first.family).toLowerCase() : firstAuthorKey(r.authors);
}

function compare(a: PaperRowData, b: PaperRowData, key: SortKey): number {
  switch (key) {
    case "title":
      return a.title.localeCompare(b.title, undefined, { sensitivity: "base", numeric: true });
    case "authors":
      return firstKey(a).localeCompare(firstKey(b), undefined, { sensitivity: "base" });
    case "journal":
      return a.journal.localeCompare(b.journal, undefined, { sensitivity: "base" });
    case "year":
      return (parseInt(a.year, 10) || 0) - (parseInt(b.year, 10) || 0);
    case "rating":
      return a.rating - b.rating;
    case "status":
      return (STATUS_ORDER[a.status] ?? 9) - (STATUS_ORDER[b.status] ?? 9);
    default:
      return a.added - b.added;
  }
}

/** A sorted copy. Rows with an empty value (no year, no journal, no authors) go last in both directions, as a reference manager does. */
export function sortPapers<T extends PaperRowData>(rows: T[], key: SortKey, dir: SortDir): T[] {
  const empty = (r: PaperRowData): boolean =>
    (key === "year" && !parseInt(r.year, 10)) || (key === "journal" && !r.journal) || (key === "authors" && !r.authors) || (key === "rating" && false);
  const sign = dir === "asc" ? 1 : -1;
  return rows
    .map((r, i) => ({ r, i }))
    .sort((x, y) => {
      const ex = empty(x.r);
      const ey = empty(y.r);
      if (ex !== ey) return ex ? 1 : -1;
      const c = compare(x.r, y.r, key) * sign;
      return c !== 0 ? c : x.i - y.i; // a stable order for equal rows
    })
    .map((x) => x.r);
}

export type Filters = { tag: string; year: string; journal: string; pdfOnly: boolean; minRating: number };
export const NO_FILTERS: Filters = { tag: "", year: "", journal: "", pdfOnly: false, minRating: 0 };

export function filtersActive(f: Filters): boolean {
  return Boolean(f.tag || f.year || f.journal || f.pdfOnly || f.minRating);
}

export function filterPapers<T extends PaperRowData>(rows: T[], f: Filters): T[] {
  return rows.filter(
    (r) =>
      (!f.tag || r.tags.includes(f.tag)) &&
      (!f.year || r.year === f.year) &&
      (!f.journal || r.journal === f.journal) &&
      (!f.pdfOnly || r.has_pdf || r.has_text) &&
      (!f.minRating || r.rating >= f.minRating),
  );
}

export type Facet = { value: string; count: number };

function tally(values: string[], limit: number, byValueDesc = false): Facet[] {
  const counts = new Map<string, number>();
  for (const v of values) if (v) counts.set(v, (counts.get(v) ?? 0) + 1);
  const out = [...counts].map(([value, count]) => ({ value, count }));
  out.sort(byValueDesc ? (a, b) => b.value.localeCompare(a.value) : (a, b) => b.count - a.count || a.value.localeCompare(b.value));
  return out.slice(0, limit);
}

/** The values the filter menus offer, with how many papers each holds: tags and journals by count, years newest first. */
export function facets(rows: PaperRowData[]): { tags: Facet[]; years: Facet[]; journals: Facet[] } {
  return {
    tags: tally(rows.flatMap((r) => r.tags), 40),
    years: tally(rows.map((r) => r.year), 60, true),
    journals: tally(rows.map((r) => r.journal), 40),
  };
}

/** Adds tags to a paper's tag list (the server keeps tags as one comma-separated text): new ones at the end, no repeats. */
export function mergeTags(current: string[], add: string): string {
  const extra = add.split(/[,，;；]/).map((t) => t.trim()).filter(Boolean);
  return [...new Set([...current, ...extra])].join(",");
}

/** The next selection when a row is clicked: a plain click selects it alone, ctrl/cmd toggles it, shift selects the range from the anchor. */
export function nextSelection(order: string[], selected: Set<string>, anchor: string | null, id: string, mods: { ctrl: boolean; shift: boolean }): Set<string> {
  if (mods.shift && anchor && order.includes(anchor)) {
    const a = order.indexOf(anchor);
    const b = order.indexOf(id);
    const [lo, hi] = a < b ? [a, b] : [b, a];
    return new Set(order.slice(lo, hi + 1));
  }
  if (mods.ctrl) {
    const next = new Set(selected);
    if (next.has(id)) next.delete(id);
    else next.add(id);
    return next;
  }
  return new Set([id]);
}
