/** The session list of the sidebar, grouped by when it was last used (Pinned, Today, Yesterday, the last week, earlier). Pure, so web/tests can check it. */

export type SessionRow = { id: string; title: string; updated: number; pinned?: number; archived?: number; status?: string | null; unread?: number };
export type SessionGroup<T extends SessionRow> = { key: "pinned" | "today" | "yesterday" | "week" | "earlier"; label: string; items: T[] };

const LABELS: Record<SessionGroup<SessionRow>["key"], string> = {
  pinned: "Pinned",
  today: "Today",
  yesterday: "Yesterday",
  week: "Previous 7 days",
  earlier: "Earlier",
};

/** Midnight (local time) at the start of the day `now` falls in, in seconds. */
function dayStart(now: Date): number {
  return new Date(now.getFullYear(), now.getMonth(), now.getDate()).getTime() / 1000;
}

/**
 * Groups sessions: pinned ones first, then by the day of their last use. Newest first inside each group; archived sessions are left out;
 * a group with nothing in it is not returned. `now` is a parameter (never read here): the page reads the clock after it is shown, and the grouping can be tested.
 */
export function groupSessions<T extends SessionRow>(rows: T[], now: Date): SessionGroup<T>[] {
  const today = dayStart(now);
  const day = 86400;
  const buckets: Record<SessionGroup<T>["key"], T[]> = { pinned: [], today: [], yesterday: [], week: [], earlier: [] };
  for (const r of rows) {
    if (r.archived) continue;
    if (r.pinned) buckets.pinned.push(r);
    else if (r.updated >= today) buckets.today.push(r);
    else if (r.updated >= today - day) buckets.yesterday.push(r);
    else if (r.updated >= today - 7 * day) buckets.week.push(r);
    else buckets.earlier.push(r);
  }
  return (Object.keys(buckets) as SessionGroup<T>["key"][])
    .filter((k) => buckets[k].length > 0)
    .map((k) => ({ key: k, label: LABELS[k], items: [...buckets[k]].sort((a, b) => b.updated - a.updated) }));
}

/** The small marker before a session's title: running, failed, or a new answer that was not opened yet. Nothing for the rest. */
export function marker(row: Pick<SessionRow, "status" | "unread">): "running" | "error" | "unread" | null {
  if (row.status === "running") return "running";
  if (row.status === "error") return "error";
  if (row.unread) return "unread";
  return null;
}

/** The sessions whose title holds every word typed (case does not matter). An empty query keeps them all. */
export function filterSessions<T extends { title: string }>(rows: T[], query: string): T[] {
  const words = query.trim().toLowerCase().split(/\s+/).filter(Boolean);
  if (!words.length) return rows;
  return rows.filter((r) => words.every((w) => r.title.toLowerCase().includes(w)));
}
