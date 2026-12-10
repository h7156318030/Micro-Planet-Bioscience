"use client";

import Link from "next/link";
import { useEffect, useMemo, useState } from "react";
import { Icon, type IconName } from "@/components/ui/icon";
import { setPinned, type ConversationSummary, type Project } from "@/lib/api";
import { filterSessions, groupSessions, marker } from "@/lib/session-groups";
import { useI18n } from "@/lib/i18n";

const iconButton = "grid size-7 shrink-0 place-items-center rounded-md text-soft hover:bg-card hover:text-ink";
const SHOWN = 60; // sessions drawn before "Show more"

/**
 * The sidebar's items after "New task" (AIPOCH's session column): Files is this project's files (what it holds and what its sessions
 * produced); Library is the papers and knowledge folders; Resource center holds the skills, tools and apps; Schedules and Compute are the
 * other modules. Pipelines are in the File menu.
 */
const NAV: { id: string; href: string; icon: IconName; label: string }[] = [
  { id: "files", href: "/project", icon: "files", label: "Files" },
  { id: "library", href: "/knowledge", icon: "papers", label: "Library" },
  { id: "resources", href: "/mounts", icon: "resources", label: "Resource center" },
  { id: "schedules", href: "/schedules", icon: "schedules", label: "Schedules" },
  // Compute: the machines and the job queue, in the settings' compute part (opened over the workspace)
  { id: "compute", href: "/settings?section=compute", icon: "compute", label: "Compute" },
];

/**
 * The session sidebar, laid out as in AIPOCH Open-Science and Claude's project view: a header with a back arrow and the project switcher, a
 * primary "New task" button, a short list of the modules, then the sessions grouped by when they were used (pinned first), each with a marker
 * for running, failed or unread. A search box narrows the list; the rest is behind "Show more".
 */
export function SessionSidebar({
  show,
  drawer,
  projectName,
  sessions,
  activeId,
  onOpen,
  onNewChat,
  onBack,
  onCollapse,
  onSwap,
  onRename,
  onDelete,
  onChanged,
  onOpenSettings,
  projectNav,
  className = "",
}: {
  show: boolean;
  drawer: "left" | "right" | null;
  /** The name of the project the workspace is in. */
  projectName: string;
  /** Every project, for the switcher beside the name. */
  projects?: Project[];
  /** The id of the project the workspace is in ("quick" for Quick task). */
  currentProject?: string;
  onSelectProject?: (id: string) => void;
  sessions: ConversationSummary[];
  activeId: string | null;
  onOpen: (id: string) => void;
  onNewChat: () => void;
  /** Goes back to the home (the project list). */
  onBack: () => void;
  /** Hides the sidebar. */
  onCollapse: () => void;
  /** Swaps the sidebar and the side panel. */
  onSwap?: () => void;
  /** Renames a session from its row. */
  onRename?: (c: ConversationSummary) => void;
  /** Deletes a session from its row (after the confirmation). */
  onDelete?: (c: ConversationSummary) => void;
  /** Called after a session was pinned or unpinned, so the list is read again. */
  onChanged?: () => void;
  /** Opens the settings over the workspace, at a section. */
  onOpenSettings?: (section: string) => void;
  /** The project the workspace is working in; its own pages are linked from the navigation. Null for Quick task. */
  projectNav: { id: string; name: string } | null;
  className?: string;
}) {
  const { t } = useI18n();
  const [query, setQuery] = useState("");
  const [searching, setSearching] = useState(false);
  const [limit, setLimit] = useState(SHOWN);
  // The clock is read after the page is shown (never while it is prepared), and again every few minutes so "Today" rolls over at midnight.
  const [now, setNow] = useState<Date | null>(null);
  const navItem = "flex w-full items-center gap-2.5 rounded-lg px-2 py-1.5 text-left text-sm text-soft hover:bg-card hover:text-ink";

  useEffect(() => {
    const first = setTimeout(() => setNow(new Date()), 0);
    const tick = setInterval(() => setNow(new Date()), 5 * 60 * 1000);
    return () => {
      clearTimeout(first);
      clearInterval(tick);
    };
  }, []);


  // Files opens the project the workspace is in; the library opens its papers for that project
  const hrefOf = (n: (typeof NAV)[number]) => {
    if (n.id === "files") return `/files?project=${encodeURIComponent(projectNav?.id ?? "quick")}`;
    if (n.id === "library" && projectNav) return `/knowledge?project=${encodeURIComponent(projectNav.id)}`;
    return n.href;
  };

  // The list cut at `limit` sessions (groups are cut where the limit falls), and how many are still hidden.
  const { groups, hiddenTotal } = useMemo(() => {
    const all = now ? groupSessions(filterSessions(sessions, query), now) : [];
    let left = limit;
    let hidden = 0;
    const shown = all
      .map((g) => {
        const items = g.items.slice(0, Math.max(0, left));
        left -= items.length;
        hidden += g.items.length - items.length;
        return { ...g, items };
      })
      .filter((g) => g.items.length > 0);
    return { groups: shown, hiddenTotal: hidden };
  }, [sessions, query, limit, now]);

  const dot = (c: ConversationSummary) => {
    const m = marker(c);
    if (!m) return <span className="size-1.5 shrink-0" aria-hidden="true" />;
    const cls = m === "running" ? "animate-pulse bg-accent" : m === "error" ? "bg-red-500" : "bg-sky-500";
    const label = m === "running" ? t("Running") : m === "error" ? t("Error") : t("New answer");
    return <span className={`size-1.5 shrink-0 rounded-full ${cls}`} title={label} aria-label={label} />;
  };

  return (
    <aside
      aria-label={t("Sessions")}
      className={`min-h-0 flex-col border-r border-line bg-panel p-4 lg:static lg:w-auto lg:shadow-none ${
        show ? "lg:flex" : "lg:hidden"
      } ${drawer === "left" ? "fixed inset-y-0 left-0 z-30 flex w-72 shadow-xl" : "hidden"} ${className}`}
    >
      <div className="flex items-center gap-1">
        <button type="button" onClick={onBack} title={t("Back to the home")} aria-label={t("Back to the home")} className={iconButton}>
          <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
            <path d="M15 6l-6 6 6 6" />
          </svg>
        </button>
        {/* The project is shown, not switched here: projects are chosen on the home (the project list), so the workspace has one project at a time. */}
        <div className="min-w-0 flex-1 px-1 py-0.5">
          <span className="block text-micro tracking-wider text-soft">{t("Project")}</span>
          <span className="block truncate font-serif text-lg font-semibold leading-tight">{projectName}</span>
        </div>
        {onSwap && (
          <button type="button" onClick={onSwap} title={t("Swap the sidebar and the side panel")} aria-label={t("Swap the sidebar and the side panel")} className={iconButton}>
            <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
              <path d="M7 4L3 8l4 4M3 8h14M17 20l4-4-4-4M21 16H7" />
            </svg>
          </button>
        )}
        <button type="button" onClick={onCollapse} title={t("Hide the sidebar")} aria-label={t("Hide the sidebar")} className={iconButton}>
          <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
            <rect x="3" y="4" width="18" height="16" rx="2" />
            <path d="M9 4v16" />
          </svg>
        </button>
      </div>

      <button
        type="button"
        onClick={onNewChat}
        className="mt-3 flex w-full items-center justify-center gap-2 rounded-lg bg-accent px-3 py-2 text-sm font-medium text-white hover:opacity-90 dark:text-black"
      >
        <Icon name="plus" size={16} /> {t("New task")}
      </button>

      <nav aria-label={t("Workspace navigation")} className="mt-3 space-y-px">
        {NAV.map((n) =>
          n.id === "compute" && onOpenSettings ? (
            <button key={n.id} type="button" onClick={() => onOpenSettings("compute")} className={navItem}>
              <Icon name={n.icon} size={16} /> {t(n.label)}
            </button>
          ) : (
            <Link key={n.id} href={hrefOf(n)} className={navItem}>
              <Icon name={n.icon} size={16} /> {t(n.label)}
            </Link>
          ),
        )}
      </nav>

      <div className="mt-4 flex items-center gap-1 px-2">
        <p className="flex-1 text-xs text-soft">{t("Sessions")}</p>
        <button
          type="button"
          onClick={() => {
            setSearching((v) => !v);
            setQuery("");
          }}
          aria-pressed={searching}
          title={t("Search sessions")}
          aria-label={t("Search sessions")}
          className={`${iconButton} !size-6 ${searching ? "text-accent" : ""}`}
        >
          <Icon name="search" size={13} />
        </button>
      </div>
      {searching && (
        <input
          autoFocus
          value={query}
          onChange={(e) => {
            setQuery(e.target.value);
            setLimit(SHOWN);
          }}
          placeholder={t("Search sessions by title")}
          aria-label={t("Search sessions by title")}
          className="mx-1 mt-1 rounded-md border border-line bg-card px-2.5 py-1 text-sm outline-none focus:border-accent"
        />
      )}

      <div className="mt-1 min-h-0 flex-1 overflow-y-auto">
        {groups.length === 0 && <p className="px-2 py-3 text-sm text-soft">{query ? t("No matching sessions.") : t("No sessions yet")}</p>}
        {groups.map((g) => (
          <section key={g.key} aria-label={t(g.label)} className="mb-2">
            <p className="px-2 pb-0.5 pt-2 text-xs text-soft">{t(g.label)}</p>
            <ul className="space-y-px">
              {g.items.map((c) => (
                <li key={c.id} className="group relative">
                  <button
                    type="button"
                    onClick={() => onOpen(c.id)}
                    title={c.title}
                    aria-current={c.id === activeId ? "true" : undefined}
                    className={`flex w-full items-center gap-2 rounded-lg px-2 py-1.5 text-left text-sm ${onRename || onDelete ? "pr-14" : ""} ${
                      c.id === activeId ? "bg-card font-medium text-ink" : "text-soft hover:bg-card hover:text-ink"
                    }`}
                  >
                    {dot(c)}
                    <span className={`min-w-0 truncate ${c.unread && c.id !== activeId ? "font-medium text-ink" : ""}`}>{c.title}</span>
                  </button>
                  <span className="absolute right-1 top-1/2 hidden -translate-y-1/2 items-center gap-0.5 group-focus-within:flex group-hover:flex">
                    <button
                      type="button"
                      onClick={() => {
                        void setPinned(c.id, !c.pinned).then(() => onChanged?.());
                      }}
                      title={c.pinned ? t("Unpin") : t("Pin")}
                      aria-label={c.pinned ? t("Unpin") : t("Pin")}
                      className={`grid size-6 place-items-center rounded-md hover:bg-paper-2 ${c.pinned ? "text-accent" : "text-soft hover:text-ink"}`}
                    >
                      ⚑
                    </button>
                    {onRename && (
                      <button type="button" onClick={() => onRename(c)} title={t("Rename")} aria-label={t("Rename")} className="grid size-6 place-items-center rounded-md text-soft hover:bg-paper-2 hover:text-ink">
                        ✎
                      </button>
                    )}
                    {onDelete && (
                      <button type="button" onClick={() => onDelete(c)} title={t("Delete")} aria-label={t("Delete")} className="grid size-6 place-items-center rounded-md text-soft hover:bg-paper-2 hover:text-red-600">
                        ✕
                      </button>
                    )}
                  </span>
                </li>
              ))}
            </ul>
          </section>
        ))}
        {hiddenTotal > 0 && (
          <button type="button" onClick={() => setLimit((n) => n + SHOWN)} className="mx-2 mb-2 rounded-md px-2 py-1 text-xs text-soft hover:bg-card hover:text-ink">
            {t("Show more")} ({hiddenTotal})
          </button>
        )}
      </div>
    </aside>
  );
}
