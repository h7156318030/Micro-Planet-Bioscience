"use client";

import Link from "next/link";
import { useState } from "react";
import { Icon } from "@/components/ui/icon";
import { archiveProject, deleteProject, getProjectSummary, projectExportUrl, renameProject, type ProjectSummary } from "@/lib/api";
import { shownProjects, type HomeProject, type ProjectSort, type ProjectView } from "@/lib/home-lists";
import { useI18n } from "@/lib/i18n";

const FIRST = 8;
const field = "rounded-lg border border-line bg-paper px-2.5 py-1.5 text-sm outline-none focus:border-accent";
const action = "rounded-md border border-line px-2.5 py-1 text-xs hover:border-accent disabled:opacity-50";

/**
 * The projects on the home page: search by name, active or archived, three orders. Each project's menu renames, archives, exports or deletes it, and leads to
 * its settings. The default project can only be opened, exported and set up.
 */
export function ProjectList({ projects, onOpen, onChanged }: { projects: HomeProject[]; onOpen: (id: string) => void; onChanged: () => void }) {
  const { t } = useI18n();
  const [query, setQuery] = useState("");
  const [view, setView] = useState<ProjectView>("active");
  const [sort, setSort] = useState<ProjectSort>("recent");
  const [all, setAll] = useState(false);
  const [menu, setMenu] = useState<string | null>(null);
  const [renaming, setRenaming] = useState<{ id: string; name: string } | null>(null);
  const [removing, setRemoving] = useState<{ id: string; summary: ProjectSummary | null } | null>(null);
  const [busy, setBusy] = useState(false);
  const [note, setNote] = useState("");

  const nameOf = (p: HomeProject) => (p.id === "quick" ? t("Quick task") : p.name);
  const shown = shownProjects(projects, { query, view, sort, nameOf });
  const listed = all || query ? shown : shown.slice(0, FIRST);
  const archivedCount = projects.filter((p) => p.archived).length;

  const run = async (work: () => Promise<unknown>, done = "") => {
    setBusy(true);
    setNote("");
    try {
      await work();
      setNote(done);
      setMenu(null);
      setRenaming(null);
      setRemoving(null);
      onChanged();
    } catch (e) {
      setNote(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  };

  const askDelete = async (id: string) => {
    setRemoving({ id, summary: null });
    try {
      const summary = await getProjectSummary(id);
      setRemoving((r) => (r?.id === id ? { id, summary } : r));
    } catch (e) {
      setNote(e instanceof Error ? e.message : String(e));
    }
  };

  return (
    <section aria-label={t("Projects")}>
      <h2 className="mb-3 flex items-center gap-2 text-[17px] font-medium">
        <Icon name="project" size={16} />
        {t("Projects")}
      </h2>
      <div className="mb-2 flex flex-wrap items-center gap-2">
        <input type="search" value={query} onChange={(e) => setQuery(e.target.value)} placeholder={t("Search projects")} aria-label={t("Search projects")} className={`${field} min-w-0 flex-1`} />
        <select value={view} onChange={(e) => setView(e.target.value as ProjectView)} aria-label={t("Which projects")} className={field}>
          <option value="active">{t("In use")}</option>
          <option value="archived">
            {t("Archived")} ({archivedCount})
          </option>
        </select>
        <select value={sort} onChange={(e) => setSort(e.target.value as ProjectSort)} aria-label={t("Order")} className={field}>
          <option value="recent">{t("Last used")}</option>
          <option value="name">{t("Name")}</option>
          <option value="sessions">{t("Most sessions")}</option>
        </select>
      </div>
      {note && (
        <p role="status" className="mb-2 rounded-lg border border-line bg-card px-3 py-2 text-xs">
          {note}
        </p>
      )}
      {shown.length === 0 ? (
        <p className="rounded-2xl border border-dashed border-line p-6 text-center text-sm text-soft">{view === "archived" && !query ? t("No archived projects.") : t("No project matches.")}</p>
      ) : (
        <ul className="divide-y divide-line rounded-2xl border border-line bg-card shadow-sm">
          {listed.map((p) => {
            const open = menu === p.id;
            return (
              <li key={p.id}>
                {renaming?.id === p.id ? (
                  <form
                    className="flex items-center gap-2 px-4 py-2.5"
                    onSubmit={(e) => {
                      e.preventDefault();
                      const name = renaming.name.trim();
                      if (name) void run(() => renameProject(p.id, name));
                    }}
                  >
                    <input
                      autoFocus
                      value={renaming.name}
                      maxLength={40}
                      onChange={(e) => setRenaming({ id: p.id, name: e.target.value })}
                      onKeyDown={(e) => e.key === "Escape" && setRenaming(null)}
                      aria-label={t("Project name")}
                      className={`${field} min-w-0 flex-1`}
                    />
                    <button type="submit" disabled={busy || !renaming.name.trim()} className={action}>
                      {t("Save")}
                    </button>
                    <button type="button" onClick={() => setRenaming(null)} className={action}>
                      {t("Cancel")}
                    </button>
                  </form>
                ) : (
                  <div className="flex items-center">
                    <button type="button" onClick={() => onOpen(p.id)} className="flex min-w-0 flex-1 items-center justify-between gap-3 px-4 py-3 text-left hover:bg-paper-2">
                      <span className="min-w-0 truncate text-[15px] font-semibold">{nameOf(p)}</span>
                      <span className="shrink-0 text-xs text-soft">{t("{n} sessions", { n: p.count })}</span>
                    </button>
                    <button
                      type="button"
                      aria-expanded={open}
                      aria-label={t("Actions for {name}", { name: nameOf(p) })}
                      title={t("Actions for {name}", { name: nameOf(p) })}
                      onClick={() => {
                        setMenu(open ? null : p.id);
                        setRemoving(null);
                      }}
                      className="mr-2 shrink-0 rounded-md px-2 py-1 text-soft hover:bg-paper-2 hover:text-ink"
                    >
                      ⋯
                    </button>
                  </div>
                )}
                {open && renaming?.id !== p.id && (
                  <div role="group" aria-label={t("Actions for {name}", { name: nameOf(p) })} className="flex flex-wrap items-center gap-2 border-t border-line bg-paper-2 px-4 py-2">
                    {p.id !== "quick" && (
                      <>
                        <button type="button" className={action} onClick={() => setRenaming({ id: p.id, name: p.name })}>
                          {t("Rename")}
                        </button>
                        <button type="button" className={action} disabled={busy} onClick={() => run(() => archiveProject(p.id, !p.archived), p.archived ? t("Project restored.") : t("Project archived. It is listed under Archived; nothing in it changed."))}>
                          {p.archived ? t("Restore") : t("Archive")}
                        </button>
                      </>
                    )}
                    <a className={action} href={projectExportUrl(p.id)} download onClick={() => setNote(t("Packing the project. With many sessions the download takes a while to start."))}>
                      {t("Export zip")}
                    </a>
                    <Link
                      className={action}
                      href="/settings?section=projects"
                      onClick={() => {
                        try {
                          localStorage.setItem("project", p.id);
                        } catch {}
                      }}
                    >
                      {t("Project settings")}
                    </Link>
                    {p.id !== "quick" && (
                      <button type="button" className="ml-auto rounded-md px-2.5 py-1 text-xs text-soft hover:text-warn" onClick={() => askDelete(p.id)}>
                        {t("Delete…")}
                      </button>
                    )}
                  </div>
                )}
                {removing?.id === p.id && (
                  <div className="space-y-2 border-t border-warn/40 px-4 py-3 text-xs">
                    <p>
                      {removing.summary
                        ? t("“{name}” holds {sessions} sessions, {tasks} tasks and {notes} memory notes.", { name: nameOf(p), sessions: removing.summary.sessions, tasks: removing.summary.tasks, notes: removing.summary.notes })
                        : t("Loading…")}
                    </p>
                    <div className="flex flex-wrap gap-2">
                      <button type="button" className={action} disabled={busy || !removing.summary} onClick={() => run(() => deleteProject(p.id, "keep"), t("Project deleted. Its sessions are in Quick task."))}>
                        {t("Delete the project, keep its sessions")}
                      </button>
                      <button
                        type="button"
                        className="rounded-md border border-warn/60 px-2.5 py-1 text-xs text-warn disabled:opacity-50"
                        disabled={busy || !removing.summary}
                        onClick={() => {
                          if (window.confirm(t("Delete “{name}” with its {sessions} sessions, their result files and its notes? This cannot be undone.", { name: nameOf(p), sessions: removing.summary?.sessions ?? 0 }))) void run(() => deleteProject(p.id, "cascade"), t("Project and its sessions deleted."));
                        }}
                      >
                        {t("Delete everything in it")}
                      </button>
                      <button type="button" className={action} onClick={() => setRemoving(null)}>
                        {t("Cancel")}
                      </button>
                    </div>
                  </div>
                )}
              </li>
            );
          })}
        </ul>
      )}
      {!query && shown.length > FIRST && (
        <button type="button" onClick={() => setAll((v) => !v)} className="mt-2 text-xs text-accent hover:underline">
          {all ? t("Show less") : t("Show all {n} projects", { n: shown.length })}
        </button>
      )}
    </section>
  );
}
