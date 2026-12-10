/** How many sessions have a finished answer the user has not opened yet, archived ones excluded (G7). */
export function countUnread(rows: { unread?: number; archived?: number }[]): number {
  return rows.filter((r) => Boolean(r.unread) && !r.archived).length;
}

/**
 * The rows the messages list shows (AIPOCH's session updates): the sessions with a new answer first, then the latest
 * others, newest first inside each group. Archived sessions are left out.
 */
export function messageRows<T extends { unread?: number; archived?: number; updated: number }>(rows: T[], limit = 8): T[] {
  const live = rows.filter((r) => !r.archived);
  const byTime = (a: T, b: T) => b.updated - a.updated;
  const fresh = live.filter((r) => Boolean(r.unread)).sort(byTime);
  const rest = live.filter((r) => !r.unread).sort(byTime);
  return [...fresh, ...rest].slice(0, limit);
}
