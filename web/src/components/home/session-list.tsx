"use client";

import { useEffect, useState } from "react";
import { Icon } from "@/components/ui/icon";
import { searchSessions, type SearchHit } from "@/lib/api";
import { shownSessions, type HomeProject, type HomeSession, type SessionState } from "@/lib/home-lists";
import { useI18n } from "@/lib/i18n";
import { relativeTime } from "@/lib/time";

const FIRST = 8;
const STEP = 20;
const field = "rounded-lg border border-line bg-paper px-2.5 py-1.5 text-sm outline-none focus:border-accent";

/** The sessions on the home page: newest first, filtered by project and state; a search looks at the titles and, a moment later, at what was said and done. */
export function SessionList({ sessions, projects, onOpen }: { sessions: HomeSession[]; projects: HomeProject[]; onOpen: (id: string) => void }) {
  const { t } = useI18n();
  const [query, setQuery] = useState("");
  const [project, setProject] = useState("all");
  const [state, setState] = useState<SessionState>("all");
  const [count, setCount] = useState(FIRST);
  const [content, setContent] = useState<{ query: string; hits: SearchHit[]; failed?: boolean } | null>(null);
  const wanted = query.trim().length >= 2 ? query.trim() : "";

  useEffect(() => {
    if (!wanted) return;
    let alive = true;
    const timer = setTimeout(() => {
      searchSessions(wanted, project === "all" ? undefined : project)
        .then((r) => alive && setContent({ query: wanted, hits: r.results }))
        .catch(() => alive && setContent({ query: wanted, hits: [], failed: true }));
    }, 400);
    return () => {
      alive = false;
      clearTimeout(timer);
    };
  }, [wanted, project]);

  const hits = content && content.query === wanted ? content.hits : [];
  const snippets = new Map(hits.map((h) => [h.id, h.snippet]));
  const archivedProjects = new Set(projects.filter((p) => p.archived).map((p) => p.id));
  const shown = shownSessions(sessions, { query, project, state, archivedProjects, found: new Set(snippets.keys()) });
  const projectName = (id: string) => (id === "quick" ? t("Quick task") : (projects.find((p) => p.id === id)?.name ?? ""));
  const reset = <T,>(set: (v: T) => void) => (v: T) => {
    set(v);
    setCount(FIRST);
  };

  return (
    <section aria-label={t("Recent sessions")}>
      <h2 className="mb-3 flex items-center gap-2 text-[17px] font-medium">
        <Icon name="history" size={16} />
        {t("Recent sessions")}
      </h2>
      <div className="mb-2 flex flex-wrap items-center gap-2">
        <input type="search" value={query} onChange={(e) => reset(setQuery)(e.target.value)} placeholder={t("Search sessions")} aria-label={t("Search sessions")} className={`${field} min-w-0 flex-1`} />
        <select value={project} onChange={(e) => reset(setProject)(e.target.value)} aria-label={t("Choose project")} className={`${field} max-w-[11rem]`}>
          <option value="all">{t("All projects")}</option>
          {projects.map((p) => (
            <option key={p.id} value={p.id}>
              {projectName(p.id)}
              {p.archived ? ` (${t("Archived")})` : ""}
            </option>
          ))}
        </select>
        <select value={state} onChange={(e) => reset(setState)(e.target.value as SessionState)} aria-label={t("State")} className={field}>
          <option value="all">{t("Any state")}</option>
          <option value="running">{t("Running")}</option>
          <option value="done">{t("Done")}</option>
          <option value="failed">{t("Failed or cut off")}</option>
          <option value="archived">{t("Archived")}</option>
        </select>
      </div>
      {wanted && (
        <p role="status" className="mb-2 text-xs text-soft">
          {!content || content.query !== wanted ? t("Searching what was said and done…") : content.failed ? t("The content search failed; only titles are searched.") : t("Titles and content searched.")}
        </p>
      )}
      {shown.length === 0 ? (
        <p className="rounded-2xl border border-dashed border-line p-6 text-center text-sm text-soft">{sessions.length === 0 ? t("Sessions you start will appear here.") : t("No session matches.")}</p>
      ) : (
        <ul className="divide-y divide-line overflow-hidden rounded-2xl border border-line bg-card shadow-sm">
          {shown.slice(0, count).map((s) => (
            <li key={s.id}>
              <button type="button" onClick={() => onOpen(s.id)} className="flex w-full items-center gap-3 px-4 py-3 text-left hover:bg-paper-2">
                <span className="min-w-0 flex-1">
                  <span className="block truncate text-sm font-medium">{s.title}</span>
                  <span className="block truncate text-xs text-soft">
                    {projectName(s.projectId)}
                    {snippets.get(s.id) ? ` · ${snippets.get(s.id)}` : ""}
                  </span>
                </span>
                <span className="shrink-0 text-xs text-soft">{relativeTime(s.updated)}</span>
              </button>
            </li>
          ))}
        </ul>
      )}
      {shown.length > count && (
        <button type="button" onClick={() => setCount((n) => n + STEP)} className="mt-2 text-xs text-accent hover:underline">
          {t("Show more ({n} left)", { n: shown.length - count })}
        </button>
      )}
    </section>
  );
}
