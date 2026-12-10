/** Helpers for the Schedules page. Pure, so web/tests can check them. */

export type Health = "paused" | "failed" | "running" | "ok" | "new";

type JobLike = { enabled: boolean; next_run: number | null; last_run: number | null; last_status: string; fail_streak?: number };

/** The state shown by a card's dot: paused, failing (the last run failed), running now, fine, or not run yet. */
export function healthOf(job: JobLike): Health {
  if (!job.enabled) return "paused";
  if (job.last_status === "failed" || (job.fail_streak ?? 0) > 0) return "failed";
  if (job.last_status === "running") return "running";
  if (job.last_run) return "ok";
  return "new";
}

/** In how long a run is due: "in 5 min", "in 3 h", "in 2 d". A time already past reads "due now". */
export function untilText(epoch: number, now: number, tr: (key: string, vars?: Record<string, string | number>) => string): string {
  const d = epoch - now;
  if (d <= 60) return tr("due now");
  if (d < 3600) return tr("in {n} min", { n: Math.round(d / 60) });
  if (d < 86400) return tr("in {n} h", { n: Math.round(d / 3600) });
  return tr("in {n} d", { n: Math.round(d / 86400) });
}

/** The job that will run next among the switched-on ones. */
export function nextUp<T extends JobLike>(jobs: T[]): T | null {
  const due = jobs.filter((j) => j.enabled && j.next_run);
  if (due.length === 0) return null;
  return due.reduce((a, b) => ((a.next_run as number) <= (b.next_run as number) ? a : b));
}

export type Preset = { id: string; label: string; kind: "daily" | "weekly" | "every" | "monthly"; time?: string; weekdays?: number[]; minutes?: number; day?: number };

/** One-click starting points for a new schedule (Monday is 0, as the server counts). */
export const PRESETS: Preset[] = [
  { id: "morning", label: "Every day at 08:00", kind: "daily", time: "08:00" },
  { id: "weekdays", label: "Weekdays at 09:00", kind: "weekly", time: "09:00", weekdays: [0, 1, 2, 3, 4] },
  { id: "monday", label: "Every Monday at 09:00", kind: "weekly", time: "09:00", weekdays: [0] },
  { id: "hourly", label: "Every hour", kind: "every", minutes: 60 },
  { id: "monthly", label: "First of every month", kind: "monthly", time: "09:00", day: 1 },
];

export type RunEntry = { job_id: string; name: string; at: number };
export type DayGroup = { day: string; offset: number; items: RunEntry[] };

const dayKey = (d: Date): string => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;

/** The runs by calendar day (this computer's clock): `offset` is how many days after today (0 = today, 1 = tomorrow). Runs keep their order. */
export function groupByDay(runs: RunEntry[], now: number): DayGroup[] {
  const today = new Date(now * 1000);
  const start = new Date(today.getFullYear(), today.getMonth(), today.getDate()).getTime();
  const groups = new Map<string, DayGroup>();
  for (const r of runs) {
    const d = new Date(r.at * 1000);
    const key = dayKey(d);
    const offset = Math.round((new Date(d.getFullYear(), d.getMonth(), d.getDate()).getTime() - start) / 86400000);
    const g = groups.get(key) ?? { day: key, offset, items: [] };
    g.items.push(r);
    groups.set(key, g);
  }
  return [...groups.values()];
}

/** A job that repeats within a day (every N minutes) is shown once per day with its count, not as a long list of times. */
export function collapseRepeats(items: RunEntry[]): { job_id: string; name: string; first: number; count: number }[] {
  const out = new Map<string, { job_id: string; name: string; first: number; count: number }>();
  for (const r of items) {
    const e = out.get(r.job_id);
    if (e) e.count += 1;
    else out.set(r.job_id, { job_id: r.job_id, name: r.name, first: r.at, count: 1 });
  }
  return [...out.values()].sort((a, b) => a.first - b.first);
}
