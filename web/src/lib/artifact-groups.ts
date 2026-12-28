import type { Artifact, TaskRecord } from "@/lib/api";
import { askedKinds, keepAsked, keepCurrent } from "./artifact-current.ts";
import { artifactRole, mentionedIn, namesAny } from "./artifact-role.ts";

/** One task's files in the Files tab (AIPOCH's "files grouped by task"). */
export type ArtifactGroup = { id: string; title: string; time: number; artifacts: Artifact[] };

const isPlan = (name: string) => /^plan\.md$/i.test(name);

/** The first line of a prompt, short enough for a group header. */
export function groupTitle(prompt: string, max = 70): string {
  const line = (prompt.split("\n").find((l) => l.trim()) ?? "").trim();
  return line.length > max ? `${line.slice(0, max - 1)}…` : line;
}

/** The files a conversation's events carry, in order: what the steps made, the plan file, and what was handed over (a handed-over file is listed even when `keep` leaves it out).
 *  The results panel's list and counts and its groups are both made from this, so they name the same files. */
export function eventFiles(events: TaskRecord["events"], keep: (a: Artifact) => boolean = () => true): Artifact[] {
  const out: Artifact[] = [];
  for (const e of events) {
    if (e.type !== "observation" && e.type !== "plan" && e.type !== "deliver") continue;
    for (const a of (e as { artifacts?: Artifact[] }).artifacts ?? []) if (e.type === "deliver" || keep(a)) out.push(a);
  }
  return out;
}

/**
 * The files of a conversation grouped by the task (turn) that made them, the newest task first. A file written again by a later
 * task belongs to that later task. A task that made no file has no group. `keep` leaves out working material such as screenshots. Of the results, only the current versions stay
 * results (artifact-current.ts). With the conversation's id, a file of another conversation's folder (one the task only read) is not a result.
 */
export function artifactGroups(turns: Pick<TaskRecord, "id" | "prompt" | "created" | "events">[], keep: (a: Artifact) => boolean = () => true, conversation = ""): ArtifactGroup[] {
  const elsewhere = (path: string) => Boolean(conversation) && /[\\/]results[\\/]/i.test(path) && !path.replace(/\\/g, "/").includes(`/results/${conversation}/`);
  const owner = new Map<string, string>();
  const said_ = new Set<string>(); // the tasks that said which files are their result
  const files = new Map<string, Artifact>();
  for (const t of turns) {
    const answer = t.events.filter((e) => e.type === "answer").map((e) => String((e as { text?: string }).text ?? "")).join("\n");
    // what the task handed over as its result (merge all deliver events so fallback deliveries never demote earlier results); null when it never said
    const deliverEvents = t.events.filter((e) => e.type === "deliver") as { artifacts?: Artifact[] }[];
    const handedPaths = deliverEvents.flatMap((e) => (e.artifacts ?? []).map((a) => a.path));
    const handed = handedPaths.length > 0 ? new Set(handedPaths) : null;
    if (handed) said_.add(t.id);
    const made = eventFiles(t.events, keep);
    const named = namesAny(answer, made);
    for (const a of made) {
      owner.set(a.path, t.id);
      const role = handed ? (handed.has(a.path) ? "final" : "intermediate") : elsewhere(a.path) ? "intermediate" : artifactRole(a, mentionedIn(answer, a.name), named);
      files.set(a.path, { ...a, role });
    }
  }
  const groups: ArtifactGroup[] = [];
  for (const t of turns) {
    const mine = [...owner.entries()].filter(([, id]) => id === t.id).map(([path]) => files.get(path)!);
    if (mine.length) groups.push({ id: t.id, title: groupTitle(t.prompt) || t.id, time: t.created, artifacts: mine });
  }
  const said = (id: string, type: "code" | "observation") =>
    (turns.find((t) => t.id === id)?.events ?? []).map((e) => (e.type === type ? String((e as { code?: string; text?: string })[type === "code" ? "code" : "text"] ?? "") : "")).join("\n");
  const inOrder = [...groups].sort((a, b) => a.time - b.time);
  keepCurrent(inOrder.map((g) => ({ artifacts: g.artifacts, code: said(g.id, "code"), seen: said(g.id, "observation"), handed: said_.has(g.id) })));
  // tasks that never said which files are the result: only the kinds the requests asked for stay in front
  keepAsked(
    inOrder.filter((g) => !said_.has(g.id)).flatMap((g) => g.artifacts),
    askedKinds(turns.map((t) => t.prompt)),
  );
  return groups.sort((a, b) => b.time - a.time);
}
