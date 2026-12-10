/** Groups for the files page and the skills page (A6 and A10 of the AIPOCH survey). Pure, so web/tests can check them. */

export type TaskFile = { session_id: string; session_title: string; time: number };

export type TaskGroup<T extends TaskFile> = { sessionId: string; title: string; time: number; files: T[] };

/**
 * The generated files, grouped by the task (session) that made them: the newest task first, and the newest file first inside
 * each task. A task's time is the time of its newest file.
 */
export function groupByTask<T extends TaskFile>(files: T[]): TaskGroup<T>[] {
  const byId = new Map<string, TaskGroup<T>>();
  for (const f of files) {
    const g = byId.get(f.session_id);
    if (g) {
      g.files.push(f);
      g.time = Math.max(g.time, f.time);
    } else {
      byId.set(f.session_id, { sessionId: f.session_id, title: f.session_title || f.session_id, time: f.time, files: [f] });
    }
  }
  const groups = [...byId.values()];
  for (const g of groups) g.files.sort((a, b) => b.time - a.time);
  return groups.sort((a, b) => b.time - a.time);
}

export type SkillGroupKey = "curated" | "mine";

/** The skills in the list, in two groups: the built-in ones (curated by the project) and the user's own. Empty groups are left out. */
export function groupSkills<T extends { source: string }>(skills: T[]): { key: SkillGroupKey; items: T[] }[] {
  const curated = skills.filter((s) => s.source !== "mine");
  const mine = skills.filter((s) => s.source === "mine");
  return [
    ...(curated.length ? [{ key: "curated" as const, items: curated }] : []),
    ...(mine.length ? [{ key: "mine" as const, items: mine }] : []),
  ];
}
