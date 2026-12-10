/**
 * U6 (docs/UI_PLAN_2026-11-13.md): the rules the left task list filters by. Pure functions with no imports at run time,
 * so they can be tested with `node --test` (see web/tests). The list component only calls them.
 */
import type { ConversationSummary } from "@/lib/api";

export type StatusFilter = "all" | "running" | "done" | "failed" | "stopped" | "open";
export type TimeFilter = "all" | "today" | "week" | "older";

export const STATUS_FILTERS: StatusFilter[] = ["all", "running", "done", "failed", "stopped", "open"];
export const TIME_FILTERS: TimeFilter[] = ["all", "today", "week", "older"];

export const isStatusFilter = (v: unknown): v is StatusFilter => typeof v === "string" && (STATUS_FILTERS as string[]).includes(v);
export const isTimeFilter = (v: unknown): v is TimeFilter => typeof v === "string" && (TIME_FILTERS as string[]).includes(v);

/** The status a task-list row shows: a running task is "running"; a finished one is done, failed or stopped; anything else
 *  (interrupted by a restart, waiting for an answer, a plan not yet run) is "open", meaning not finished. */
export function statusKind(c: Pick<ConversationSummary, "status">, live = false): Exclude<StatusFilter, "all"> {
  if (live || c.status === "running") return "running";
  if (c.status === "done") return "done";
  if (c.status === "error") return "failed";
  if (c.status === "cancelled") return "stopped";
  return "open";
}

/** Which day group a timestamp (seconds) falls in, relative to `now` (ms). */
export function dayBucket(updated: number, now: number): "Today" | "Yesterday" | "Within 7 days" | "Earlier" {
  const d = new Date(now);
  const start = new Date(d.getFullYear(), d.getMonth(), d.getDate()).getTime();
  const t = updated * 1000;
  if (t >= start) return "Today";
  if (t >= start - 86_400_000) return "Yesterday";
  if (t >= start - 6 * 86_400_000) return "Within 7 days";
  return "Earlier";
}

/** Today; the last seven days (today included); older than that. "all" keeps everything. */
export function matchesTime(updated: number, filter: TimeFilter, now: number): boolean {
  if (filter === "all") return true;
  const bucket = dayBucket(updated, now || updated * 1000);
  if (filter === "today") return bucket === "Today";
  if (filter === "week") return bucket !== "Earlier";
  return bucket === "Earlier";
}

export type FilterState = { status: StatusFilter; time: TimeFilter; archived: boolean; now: number };

/** The rows the list shows: archived ones only when the archive view is on, then the status and time filters. */
export function applyFilters<T extends ConversationSummary>(rows: T[], liveId: string | null, f: FilterState): T[] {
  return rows.filter((c) => {
    if (!!c.archived !== f.archived) return false;
    if (f.status !== "all" && statusKind(c, c.id === liveId) !== f.status) return false;
    return matchesTime(c.updated, f.time, f.now);
  });
}

/** Ids to select for "select all" in the visible rows. */
export function visibleIds(rows: ConversationSummary[]): string[] {
  return rows.map((c) => c.id);
}
