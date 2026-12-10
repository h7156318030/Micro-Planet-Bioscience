// What "restore the default permissions" did, as lines for the page. Pure functions, tested in web/tests/restore-summary.test.mts.

export type Restored = { overwrite: boolean; added: string[]; kept: string[]; reset: string[] };
/** One line: an English source string with {list} where the action names go, and those names (the page translates the string and writes the list). */
export type RestoreLine = { key: string; list: string[] };

/** The lines that say what changed and what was left alone. Names are given through `label` so the page can show an action's own label. */
export function restoreLines(r: Restored, label: (name: string) => string = (n) => n): RestoreLine[] {
  const names = (xs: string[]) => xs.map(label);
  if (r.overwrite) {
    return r.reset.length > 0
      ? [{ key: "Back to the default: {list}", list: names(r.reset) }]
      : [{ key: "Every action already had its default.", list: [] }];
  }
  const lines: RestoreLine[] = [];
  if (r.added.length > 0) lines.push({ key: "Filled in with the default: {list}", list: names(r.added) });
  if (r.kept.length > 0) lines.push({ key: "Your own choices were kept: {list}", list: names(r.kept) });
  if (lines.length === 0) lines.push({ key: "Nothing was missing, and none of your choices differs from the default.", list: [] });
  return lines;
}
