// The replay of a finished conversation: the first N of its events are shown, and each step waits for the time the task really took.
// Pure: type imports only, so web/tests can check it with `node --test`.
import type { AgentEvent, TaskRecord } from "@/lib/api";

/** How many events the conversation has, in order across its tasks. */
export function totalEvents(turns: TaskRecord[]): number {
  return turns.reduce((n, t) => n + t.events.length, 0);
}

/** The conversation as it was after its first `shown` events: the tasks reached so far, and in the last of them only the events shown. */
export function visibleTurns(turns: TaskRecord[], shown: number): TaskRecord[] {
  let left = Math.max(0, shown);
  const out: TaskRecord[] = [];
  for (const t of turns) {
    if (left <= 0) break;
    const n = t.events.length;
    out.push(n <= left ? t : { ...t, events: t.events.slice(0, left) });
    left -= n;
  }
  return out;
}

/** Milliseconds to wait before showing the next event, from the time between the last shown event and that one (capped, so a long pause
 *  does not stall the replay), divided by the speed. A step without times waits a fixed short time. */
export function nextDelay(events: AgentEvent[], shown: number, speed: number): number {
  const before = shown > 0 ? events[shown - 1]?.ts : undefined;
  const after = events[shown]?.ts;
  const gapSeconds = typeof before === "number" && typeof after === "number" ? Math.max(0, after - before) : NaN;
  const base = Number.isFinite(gapSeconds) ? Math.min(2500, Math.max(250, gapSeconds * 1000)) : 600;
  return Math.round(base / Math.max(0.25, speed));
}
