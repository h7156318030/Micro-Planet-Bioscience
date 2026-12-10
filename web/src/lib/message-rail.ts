import type { TaskRecord } from "./api.ts";

export const MAX_TICKS = 40; // a longer conversation shows its latest messages here; the earlier ones are still reached with the fold at the top
const PREVIEW_ANSWER = 140;

export type RailTurn = { id: string; title: string; snippet: string };

/** One row of the rail per message of the conversation: the question's first line, and the start of the answer under it. */
export function railTurns(turns: TaskRecord[]): RailTurn[] {
  return turns.map((t) => {
    const answer = t.events
      .filter((e) => e.type === "answer")
      .map((e) => String((e as { text?: string }).text ?? ""))
      .join("\n")
      .replace(/\s+/g, " ")
      .trim();
    const first = (t.prompt || "").split(/\n/).find((l) => l.trim()) ?? "";
    return { id: t.id, title: first.trim().slice(0, 80), snippet: answer.slice(0, PREVIEW_ANSWER) };
  });
}

/** The turn the reader is on: the last one whose top is above a line a little below the top of the scrolling column. */
export function activeTurnId(tops: { id: string; top: number }[], line: number): string | null {
  let current: string | null = tops.length ? tops[0].id : null;
  for (const t of tops) if (t.top <= line) current = t.id;
  return current;
}
