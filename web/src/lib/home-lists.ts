/** The filtering, searching and sorting of the home page's lists of projects, sessions and skills. */

export type HomeProject = { id: string; name: string; count: number; updated?: number; archived?: boolean };
export type HomeSession = { id: string; title: string; updated: number; projectId: string; status: string | null; archived?: boolean };
export type ProjectView = "active" | "archived";
export type ProjectSort = "recent" | "name" | "sessions";
export type SessionState = "all" | "running" | "done" | "failed" | "archived";

const has = (text: string, query: string) => text.toLocaleLowerCase().includes(query.trim().toLocaleLowerCase());

/** The projects of one view, searched by name. The default project ("quick") stays first. */
export function shownProjects(projects: HomeProject[], o: { query: string; view: ProjectView; sort: ProjectSort; nameOf: (p: HomeProject) => string }): HomeProject[] {
  const order: Record<ProjectSort, (a: HomeProject, b: HomeProject) => number> = {
    recent: (a, b) => (b.updated ?? 0) - (a.updated ?? 0),
    name: (a, b) => o.nameOf(a).localeCompare(o.nameOf(b), "zh-CN"),
    sessions: (a, b) => b.count - a.count,
  };
  return projects
    .filter((p) => Boolean(p.archived) === (o.view === "archived") && has(o.nameOf(p), o.query))
    .sort((a, b) => Number(b.id === "quick") - Number(a.id === "quick") || order[o.sort](a, b));
}

const STATES: Record<Exclude<SessionState, "all" | "archived">, string[]> = {
  running: ["running", "queued"],
  done: ["done"],
  failed: ["error", "interrupted"],
};

/**
 * The sessions to list, newest first. Archived sessions, and the sessions of archived projects, are listed only when asked for (the "archived" state, or that
 * project picked). A search matches the title, or the session ids a search of the content found (`found`).
 */
export function shownSessions(sessions: HomeSession[], o: { query: string; project: string; state: SessionState; archivedProjects: Set<string>; found?: Set<string> }): HomeSession[] {
  return sessions
    .filter((s) => {
      if (o.project !== "all" && s.projectId !== o.project) return false;
      if (o.state === "archived") {
        if (!s.archived) return false;
      } else {
        if (s.archived) return false;
        if (o.project === "all" && o.archivedProjects.has(s.projectId)) return false;
        if (o.state !== "all" && !STATES[o.state].includes(s.status ?? "")) return false;
      }
      return !o.query.trim() || has(s.title, o.query) || Boolean(o.found?.has(s.id));
    })
    .sort((a, b) => b.updated - a.updated);
}

export type StartSkill = { id: string; title: string; description: string; category: string; source: "builtin" | "mine"; enabled: boolean; status?: string };

/** The skills offered to start from: the ones in use, searched and by category; those used most come first, then the user's own, then by name. */
export function shownSkills<T extends StartSkill>(skills: T[], o: { query: string; category: string; used: Record<string, number>; searchText?: (s: T) => string }): T[] {
  return skills
    .filter((s) => s.enabled && s.status !== "candidate")
    .filter((s) => (o.category === "all" ? true : o.category === "mine" ? s.source === "mine" : s.category === o.category))
    .filter((s) => !o.query.trim() || has(o.searchText ? o.searchText(s) : `${s.title} ${s.id} ${s.description} ${s.category}`, o.query))
    .sort((a, b) => (o.used[b.id] ?? 0) - (o.used[a.id] ?? 0) || Number(b.source === "mine") - Number(a.source === "mine") || a.title.localeCompare(b.title, "zh-CN"));
}

/** The categories with the most skills in use, for the buttons above the list. */
export function topCategories(skills: StartSkill[], limit = 6): string[] {
  const count = new Map<string, number>();
  for (const s of skills) if (s.enabled && s.status !== "candidate" && s.category) count.set(s.category, (count.get(s.category) ?? 0) + 1);
  return [...count].sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0])).slice(0, limit).map(([c]) => c);
}
