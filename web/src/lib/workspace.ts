/**
 * Pure helpers and constants of the workspace page (moved out of page.tsx by U9, docs/UI_PLAN_2026-11-13.md).
 * No run-time imports: types only, so web/tests can check them with `node --test`.
 */
import type { Artifact, TaskRecord } from "@/lib/api";
import type { ModeOption } from "@/components/conversation/mode-picker";

// Status and label texts are English source strings; the UI translates them at render time.
export const STATE_LABEL: Record<string, string> = {
  starting: "Starting the agent…",
  queued: "Queued, waiting for a free agent…",
  retrieving: "Choosing relevant tools…",
  running: "The agent is thinking…",
};
/**
 * The screenshots the agent takes to see a page or the screen (ui_data/browser_shots, ui_data/computer_shots). They are working material:
 * they show inside the step that took them, and nowhere else. Not in the answer's pictures, not in the Files list, not in the file count.
 */
const WORKING_PICTURES = /(^|[\\/])(computer_shots|browser_shots)[\\/]/i;
export function isWorkingPicture(a: { path: string }): boolean {
  return WORKING_PICTURES.test(a.path);
}

/** Pictures and videos the task made for the answer (charts, figures, rendered pages), each once, in the order they appeared. */
export function mediaOf(events: TaskRecord["events"]): Artifact[] {
  const seen = new Set<string>();
  const out: Artifact[] = [];
  for (const e of events) {
    if (e.type !== "observation" && e.type !== "deliver") continue;
    for (const a of ((e as { artifacts?: Artifact[] }).artifacts ?? [])) {
      if ((a.kind === "image" || a.kind === "video") && !isWorkingPicture(a) && !seen.has(a.path)) {
        seen.add(a.path);
        out.push(a);
      }
    }
  }
  return out;
}

/** All deliverable files produced in a task's observations/deliver events (images, tables, PDFs, docs), deduplicated in order. */
export function artifactsOf(events: TaskRecord["events"]): Artifact[] {
  const seen = new Set<string>();
  const out: Artifact[] = [];
  for (const e of events) {
    if (e.type !== "observation" && e.type !== "deliver") continue;
    for (const a of ((e as { artifacts?: Artifact[] }).artifacts ?? [])) {
      if (!isWorkingPicture(a) && !seen.has(a.path)) {
        seen.add(a.path);
        out.push(a);
      }
    }
  }
  return out;
}

/** Files attached by the user when sending a message, deduplicated so server-persisted paths replace optimistic draft entries. */
export function attachmentsOf(events: TaskRecord["events"]): { name: string; path: string; kind?: string; size?: number }[] {
  const all = events.filter((e) => e.type === "attachments");
  const persisted = all.filter((e) => (e as { seq?: number }).seq !== 0);
  const source = persisted.length > 0 ? persisted : all;
  const seenPaths = new Set<string>();
  const seenNames = new Set<string>();
  const out: { name: string; path: string; kind?: string; size?: number }[] = [];
  for (const e of source) {
    for (const f of ((e as { files?: { name: string; path: string; kind?: string; size?: number }[] }).files ?? [])) {
      if (!f?.path || seenPaths.has(f.path) || (f.name && seenNames.has(f.name))) continue;
      seenPaths.add(f.path);
      if (f.name) seenNames.add(f.name);
      out.push(f);
    }
  }
  return out;
}
export const PROCESS = new Set(["reasoning", "code", "observation", "notice", "tool", "subagent"]);

/** Consecutive working steps are drawn together on a left rule; answers and reviews stand alone. */
export function groupEvents(events: TaskRecord["events"]) {
  const groups: { process: boolean; items: TaskRecord["events"] }[] = [];
  for (const ev of events) {
    const process = PROCESS.has(ev.type);
    const last = groups[groups.length - 1];
    if (process && last?.process) last.items.push(ev);
    else groups.push({ process, items: [ev] });
  }
  return groups;
}

export const REVISE_PROMPT = "Work through the independent review above point by point: for each point, check the evidence again; where it holds, correct the answer, and where it does not, say why. Then give the full revised answer and list what changed.";
export const HIDDEN = new Set(["status", "tools", "plan", "done", "suggestions", "feedback", "rating", "llm", "ask", "permission", "deliver", "attachments"]);

// Messages the app sends itself while it works (the size it gave a task, reminders to the model, a plan check that found nothing open): of no use to the reader. Records made before
// they were marked are known by how they begin.
const REMINDER_KINDS = new Set(["tier", "routing", "internal"]);
const REMINDER_TEXT = /^(?:Complex task:|Medium task:|Routed by the classification service|This continues a task with several parts|Plan first:|The plan still has|The plan is too thin|The judge thinks|\d+ rounds of tool work so far|The (?:agent|answer) .{0,80}(?:asked to|has been asked))/;

export function isReminder(e: { type: string; kind?: string; text?: string; plan_check?: { open?: unknown[] } }): boolean {
  if (e.type !== "notice") return false;
  if (e.kind === "plan_check") return !e.plan_check?.open?.length;
  return REMINDER_KINDS.has(e.kind ?? "") || REMINDER_TEXT.test(e.text ?? "");
}

/** How a task runs. Two modes. plan: the plan and its questions come first; once you approve, the run goes without questions.
 *  auto: no approval and no questions; the assumptions are written in the answer. Questions are never asked during a run. */
export type TaskMode = "plan" | "auto";
export const TASK_MODES: { id: TaskMode; label: string; hint: string }[] = [
  { id: "plan", label: "Plan first, then run", hint: "Shows the plan and any questions before the run. Once you approve, it runs without asking anything" },
  { id: "auto", label: "Fully automatic", hint: "Plans and runs at once, with no approval and no questions. Its assumptions are written in the answer" },
];
/** The old middle mode ("ask") is read as plan: it asked during the run, which the two modes no longer do. */
export const isTaskMode = (v: string | null): v is TaskMode => v === "plan" || v === "auto";

/** Sub-agents for the next task: off = none; auto = only a piece that would take over five minutes on its own; fast = only when the split
 *  makes the whole task at least three times faster. The count caps how many run at once. */
export type Delegation = "off" | "auto" | "fast";
export const DELEGATIONS: ModeOption[] = [
  { id: "off", label: "Off", hint: "The main agent works alone, one step at a time" },
  { id: "auto", label: "Auto", hint: "A piece goes to a sub-agent only if it would take more than five minutes on its own; everything shorter is done by the main agent" },
  { id: "fast", label: "Full speed", hint: "The work is split only when that makes the whole task at least three times faster" },
];
export const isDelegation = (v: string | null): v is Delegation => v === "off" || v === "auto" || v === "fast";

export function runsOfCount(events: TaskRecord["events"]): number {
  return events.filter((e) => e.type === "code").length;
}

/** A greeting key for the time of day; translate it when shown. */
export function greeting(): string {
  const h = new Date().getHours();
  return h < 6 ? "Working late" : h < 12 ? "Good morning" : h < 18 ? "Good afternoon" : "Good evening";
}

export function clock(sec: number): string {
  const h = Math.floor(sec / 3600);
  const m = Math.floor((sec % 3600) / 60);
  const s = sec % 60;
  return h ? `${h}h ${m}m ${s}s` : m ? `${m}m ${s}s` : `${s}s`;
}
