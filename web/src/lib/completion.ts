// What a finished task did, for the line under its answer (U4-3): how long it took, how many files it made, how many code runs.
import { clock, isWorkingPicture } from "./workspace.ts";

type Ev = { type: string; ts?: number; artifacts?: { path?: string; name?: string }[] };

export type Completion = { seconds: number | null; artifacts: number; codeRuns: number };

/** The numbers for a task's events. Seconds run from the first event to the done event (null when the task did not finish). */
export function completionOf(events: Ev[]): Completion {
  const stamps = events.map((e) => e.ts).filter((t): t is number => typeof t === "number");
  const done = events.find((e) => e.type === "done");
  const seconds = done && typeof done.ts === "number" && stamps.length ? Math.max(0, Math.round(done.ts - Math.min(...stamps))) : null;
  const files = new Set<string>();
  for (const e of events) {
    for (const a of e.artifacts ?? []) if (!isWorkingPicture({ path: a.path ?? "" })) files.add(a.path ?? a.name ?? "");
  }
  files.delete("");
  return { seconds, artifacts: files.size, codeRuns: events.filter((e) => e.type === "code").length };
}

/** The short line, in the order a reader looks for it: time, files, code runs. Empty parts are left out. */
export function completionText(c: Completion, labels: { took: (s: string) => string; files: (n: number) => string; runs: (n: number) => string }): string {
  return [
    c.seconds !== null ? labels.took(clock(c.seconds)) : "",
    c.artifacts ? labels.files(c.artifacts) : "",
    c.codeRuns ? labels.runs(c.codeRuns) : "",
  ].filter(Boolean).join(" · ");
}
