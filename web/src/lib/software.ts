/** Which listed software and data are shown for a filter, and how many there are of each. Pure, so web/tests can check it. */

export type SoftwareFilter = "all" | "installed" | "missing";
type Row = { name: string; description: string; installed?: boolean };

/** An entry the server could not check (installed undefined) counts in "all" only: it is claimed neither way. */
export function softwareCounts(rows: Row[]): { all: number; installed: number; missing: number } {
  return { all: rows.length, installed: rows.filter((r) => r.installed === true).length, missing: rows.filter((r) => r.installed === false).length };
}

/** The rows of a filter that match the words, the installed ones first, each group in the order it came. */
export function softwareRows<T extends Row>(rows: T[], filter: SoftwareFilter, query: string): T[] {
  const q = query.trim().toLowerCase();
  const picked = rows.filter((r) => (filter === "all" || r.installed === (filter === "installed")) && (!q || `${r.name} ${r.description}`.toLowerCase().includes(q)));
  const rank = (r: T) => (r.installed === false ? 1 : 0);
  return [...picked].sort((a, b) => rank(a) - rank(b));
}
