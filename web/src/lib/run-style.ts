/**
 * How a task keeps going after its first run, chosen in the composer's options for the next message only.
 * - once: the task runs and ends (the usual way).
 * - goal: the person states what must be true at the end; the agent keeps working, round after round, until a judge finds the goal met (or the round cap, or Stop).
 * - loop: the same instruction is run again every N minutes in the same conversation, up to a count (watching something, a regular check).
 * A goal asks "is it done yet?" and goes on at once; a loop asks "what is it now?" and waits for the clock.
 */
export type RunStyle = { kind: "once" | "goal" | "loop"; rounds: number; minutes: number; runs: number };

export const ONCE: RunStyle = { kind: "once", rounds: 5, minutes: 60, runs: 10 };
export const GOAL_ROUNDS = [2, 3, 5, 8, 12];
export const LOOP_MINUTES = [5, 10, 30, 60, 180, 720, 1440];
export const LOOP_RUNS = [2, 5, 10, 24, 50];

/** "10 min", "3 h", "1 day": an interval in minutes, short. */
export function intervalLabel(minutes: number): string {
  if (minutes % 1440 === 0) return `${minutes / 1440} d`;
  if (minutes % 60 === 0) return `${minutes / 60} h`;
  return `${minutes} min`;
}

/** What the request that sets the style on the server carries, or null for a plain task. */
export function styleRequest(style: RunStyle, conversationId: string, text: string) {
  if (style.kind === "once") return null;
  return style.kind === "goal"
    ? { conversation_id: conversationId, kind: "goal" as const, text, max_rounds: style.rounds }
    : { conversation_id: conversationId, kind: "loop" as const, text, minutes: style.minutes, max_runs: style.runs };
}
