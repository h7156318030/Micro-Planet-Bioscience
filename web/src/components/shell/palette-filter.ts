/**
 * U7 (docs/UI_PLAN_2026-11-13.md): the command palette's search. Pure, with no run-time imports, so web/tests can check it.
 * Every word typed must appear somewhere in the item (label, hint or keywords); a label that starts with the first word ranks first.
 */

export type PaletteEntry = { id: string; label: string; hint?: string; keywords?: string };

export function filterPalette<T extends PaletteEntry>(items: T[], query: string, limit = 60): T[] {
  const terms = query.trim().toLowerCase().split(/\s+/).filter(Boolean);
  if (!terms.length) return items.slice(0, limit);
  const matched = items.filter((it) => {
    const haystack = `${it.label} ${it.hint ?? ""} ${it.keywords ?? ""}`.toLowerCase();
    return terms.every((term) => haystack.includes(term));
  });
  const first = terms[0];
  // Stable: items that start with the first word come before the rest; the original order is kept inside each group.
  const starts = (it: T) => (it.label.toLowerCase().startsWith(first) ? 0 : 1);
  return [...matched].sort((a, b) => starts(a) - starts(b)).slice(0, limit);
}
