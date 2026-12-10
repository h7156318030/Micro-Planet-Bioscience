import type { AgentEvent, Artifact, PlanStep, TaskRecord } from "@/lib/api";
import { eventFiles } from "@/lib/artifact-groups";
import { buildLedger } from "@/lib/citations";
import { isWorkingPicture } from "@/lib/workspace";

/** What the workspace shows about the turns of one conversation (N4). Pure: it is derived from the turns and holds no state, so
 *  the page calls it once per change of the turns. */
export function deriveTurnView(turns: TaskRecord[]) {
  const allEvents: AgentEvent[] = turns.flatMap((t) => t.events);
  const lastTurnEvents: AgentEvent[] = turns.length ? turns[turns.length - 1].events : [];
  // the to-do strip keeps the latest plan of the conversation, so a later quick question (which makes no plan) does not clear it
  const plan: PlanStep[] | null = (() => {
    for (let i = allEvents.length - 1; i >= 0; i--) {
      const e = allEvents[i];
      if (e.type === "plan") return e.steps;
    }
    return null;
  })();
  // the loop reports what it has used so far after each step: the latest report is the one to show
  const toolsEvent = (() => {
    for (let i = lastTurnEvents.length - 1; i >= 0; i--) {
      const e = lastTurnEvents[i];
      if (e.type === "tools") return e;
    }
    return null;
  })();
  const tools = toolsEvent ? toolsEvent.tools : null;
  const knowHow = toolsEvent?.know_how ?? [];
  const artifacts = (() => {
    const seen = new Map<string, Artifact>();
    // the Files list: what the task made. The screenshots it took are working material and show in their own step (workspace.ts)
    for (const a of eventFiles(allEvents, (x) => !isWorkingPicture(x))) seen.set(a.path, a);
    return [...seen.values()];
  })();
  const ledger = buildLedger(allEvents);
  // The text of the answers in this conversation: a source the answer names is "cited" in the sources panel (T16).
  const answerText = allEvents.filter((e) => e.type === "answer").map((e) => String((e as { text?: string }).text ?? "")).join("\n");
  const lastStatus = (() => {
    for (let i = lastTurnEvents.length - 1; i >= 0; i--) {
      const e = lastTurnEvents[i];
      if (e.type === "status") return e.state;
    }
    return "starting";
  })();
  return { allEvents, lastTurnEvents, plan, toolsEvent, tools, knowHow, artifacts, ledger, answerText, lastStatus };
}

/** The last vote a turn has (up, down, or none once it was cleared). */
export function voteOf(t: TaskRecord) {
  for (let i = t.events.length - 1; i >= 0; i--) {
    const e = t.events[i];
    if (e.type === "feedback") return e.vote;
  }
  return null;
}

/** The last rating a turn has, or null. */
export function ratingOf(t: TaskRecord): { score: number | null; comment: string } | null {
  for (let i = t.events.length - 1; i >= 0; i--) {
    const e = t.events[i];
    if (e.type === "rating") return { score: e.score, comment: e.comment };
  }
  return null;
}

/** The seconds shown for the current or last task: the live count while it runs, else the span of its first and last events. */
export function secondsOf(lastTurn: TaskRecord | null, running: boolean, elapsed: number): number {
  if (running) return elapsed;
  const stamps = (lastTurn?.events ?? []).map((e) => (e as { ts?: number }).ts).filter((t): t is number => typeof t === "number");
  return stamps.length > 1 ? Math.round(stamps[stamps.length - 1] - stamps[0]) : 0;
}
