// What the folded working-steps line shows: how many steps ran, for how long, and which one is running or ran last.
// Pure: type imports only, so web/tests can check it with `node --test`.
import type { AgentEvent } from "@/lib/api";

/** The one-line title the model writes as the first comment of a code block ("# Query TP53 variants"). */
export function codeTitle(code: string): string {
  const first = code.trimStart().split(/\r?\n/, 1)[0] ?? "";
  const m = /^#\s*(.{2,60})$/.exec(first.trim());
  return m && !/^(-\*-|!|%)/.test(m[1]) ? m[1].trim() : "";
}

const HANDOFF = /^(?:#[^\n]*\n)?\s*(delegate_task|wait_subagents)\(/;

/** The steps that only say a sub-agent was started or waited for (the sub-agent's own card says it): the call, and the reply that belongs to it. */
export function handoffEvents(items: AgentEvent[]): Set<AgentEvent> {
  const out = new Set<AgentEvent>();
  let waiting = false;
  for (const e of items) {
    if (e.sub) continue;
    if (e.type === "code") {
      const m = HANDOFF.exec(e.code.trimStart());
      if (m) out.add(e);
      waiting = m?.[1] === "wait_subagents";
    } else if (e.type === "observation") {
      if (waiting || e.text.startsWith("Started sub-agent ")) out.add(e);
      waiting = false;
    }
  }
  return out;
}

/** The numbers and the current step of a run of working steps. `current` is the title of the latest code step ("" when there is none). */
export function processSummary(items: AgentEvent[]): { steps: number; secs: number; current: string } {
  const steps = items.filter((e) => e.type === "code" || e.type === "tool").length;
  const secs = items.reduce((n, e) => n + (e.type === "code" || e.type === "observation" ? (e.elapsed ?? 0) : 0), 0);
  let current = "";
  for (let i = items.length - 1; i >= 0; i--) {
    const e = items[i];
    if (e.type === "code") {
      current = codeTitle(e.code);
      break;
    }
  }
  return { steps, secs, current };
}
