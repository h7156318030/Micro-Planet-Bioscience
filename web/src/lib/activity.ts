/** What the line above the composer shows: the sub-agents of the running task and the background jobs. Pure, so web/tests can check it. */

export type RunningAgent = { id: string; title: string; started: number };
type Job = { id: string; status: string; ended?: number };
type Event = { type: string; id?: string; status?: string; title?: string; task?: string; ts?: number };

/** A failed job is shown for this long, unless it is dismissed first. */
export const FAILED_SHOWN_SECONDS = 1800;

/** The sub-agents still working, from the events of the running task: each is named by its short title (its task when it has none). */
export function runningAgents(events: Event[]): RunningAgent[] {
  const found = new Map<string, RunningAgent>();
  for (const e of events) {
    if (e.type !== "subagent" || !e.id) continue;
    if (e.status === "running") found.set(e.id, { id: e.id, title: e.title || (e.task ?? "").slice(0, 80), started: e.ts ?? 0 });
    else found.delete(e.id);
  }
  return [...found.values()];
}

/** The jobs worth a line: those running, and those that failed lately and were not dismissed. A job that finished well is not one. */
export function activitySummary<T extends Job>(jobs: T[], hidden: string[], now: number): { running: T[]; failed: T[] } {
  return {
    running: jobs.filter((j) => j.status === "running"),
    failed: jobs.filter((j) => j.status === "failed" && !hidden.includes(j.id) && now - (j.ended ?? 0) < FAILED_SHOWN_SECONDS),
  };
}

/** "45 s", "3 min": how long since a moment. */
export function since(started: number, now: number): string {
  const s = Math.max(0, Math.round(now - started));
  return s >= 60 ? `${Math.floor(s / 60)} min` : `${s} s`;
}
