"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import Link from "next/link";
import { relativeTime } from "@/lib/time";
import { useI18n } from "@/lib/i18n";
import { setPinned, type ConversationSummary, type Project, type SearchHit } from "@/lib/api";
import {
  STATUS_FILTERS,
  TIME_FILTERS,
  applyFilters,
  dayBucket,
  isStatusFilter,
  isTimeFilter,
  statusKind,
  type StatusFilter,
  type TimeFilter,
} from "@/components/history/history-filter";

export { dayBucket } from "@/components/history/history-filter";

const PIN_KEY = "pinnedConversations";
const COLLAPSED_KEY = "collapsedProjects";
const FILTER_KEY = "historyFilters";

type Group = { key: string; label: string; project?: Project; items: ConversationSummary[] };
export type BulkAction = "archive" | "restore" | "delete";

const STATUS_LABEL: Record<StatusFilter, string> = {
  all: "All statuses",
  running: "Running",
  done: "Done",
  failed: "Failed",
  stopped: "Stopped",
  open: "Not finished",
};
const TIME_LABEL: Record<TimeFilter, string> = {
  all: "Any time",
  today: "Today",
  week: "Last 7 days",
  older: "Earlier",
};

function readPins(): string[] {
  try {
    const v = JSON.parse(localStorage.getItem(PIN_KEY) ?? "[]");
    return Array.isArray(v) ? v.filter((x) => typeof x === "string") : [];
  } catch {
    return [];
  }
}

function readCollapsed(): Set<string> {
  try {
    const v = JSON.parse(localStorage.getItem(COLLAPSED_KEY) ?? "[]");
    return new Set(Array.isArray(v) ? v.filter((x) => typeof x === "string") : []);
  } catch {
    return new Set();
  }
}

function readFilters(): { status: StatusFilter; time: TimeFilter } {
  try {
    const v = JSON.parse(localStorage.getItem(FILTER_KEY) ?? "{}");
    return {
      status: isStatusFilter(v?.status) ? v.status : "all",
      time: isTimeFilter(v?.time) ? v.time : "all",
    };
  } catch {
    return { status: "all", time: "all" };
  }
}

function Highlight({ text, query }: { text: string; query: string }) {
  const q = query.trim();
  const i = q ? text.toLowerCase().indexOf(q.toLowerCase()) : -1;
  if (i < 0) return <>{text}</>;
  return (
    <>
      {text.slice(0, i)}
      <mark className="rounded bg-accent-soft px-0.5 text-inherit">{text.slice(i, i + q.length)}</mark>
      {text.slice(i + q.length)}
    </>
  );
}

export function HistoryList({
  convs,
  activeId,
  query,
  runningId,
  projects = [],
  view = "time",
  activeProject,
  onSelectProject,
  onNewInProject,
  hits = null,
  onOpen,
  onRename,
  onMove,
  onDelete,
  onBulk,
  onChanged,
}: {
  convs: ConversationSummary[];
  /** search results across all sessions (titles, questions and answers); null: show the normal list */
  hits?: SearchHit[] | null;
  activeId: string | null;
  query: string;
  runningId: string | null;
  projects?: Project[];
  /** "project": every project is a section with its own sessions; "time": the sessions by day, as before */
  view?: "project" | "time";
  activeProject?: string;
  onSelectProject?: (id: string) => void;
  onNewInProject?: (id: string) => void;
  onMove?: (c: ConversationSummary, projectId: string) => void;
  onOpen: (id: string) => void;
  onRename: (c: ConversationSummary, title: string) => void;
  onDelete: (c: ConversationSummary) => void;
  /** U6: archive, restore or delete several sessions at once (the page confirms a delete once for the whole selection) */
  onBulk?: (action: BulkAction, items: ConversationSummary[]) => void;
  /** called after the legacy pins were moved to the server, so the list shows the server's answer */
  onChanged?: () => void;
}) {
  const { t } = useI18n();
  const [collapsed, setCollapsed] = useState<Set<string>>(new Set());
  const [editing, setEditing] = useState<string | null>(null);
  const [menuFor, setMenuFor] = useState<string | null>(null);
  const [moving, setMoving] = useState(false);
  const [draft, setDraft] = useState("");
  const box = useRef<HTMLInputElement>(null);
  const [now, setNow] = useState(0);
  const [status, setStatus] = useState<StatusFilter>("all");
  const [time, setTime] = useState<TimeFilter>("all");
  const [archivedView, setArchivedView] = useState(false);
  const [selecting, setSelecting] = useState(false);
  const [picked, setPicked] = useState<Set<string>>(new Set());

  useEffect(() => {
    const timer = setTimeout(() => {
      const legacy = readPins();
      if (legacy.length) {
        try {
          localStorage.removeItem(PIN_KEY);
        } catch {}
        Promise.all(legacy.map((id) => setPinned(id, true).catch(() => null))).then(() => onChanged?.());
      }
      setCollapsed(readCollapsed());
      const f = readFilters();
      setStatus(f.status);
      setTime(f.time);
      setNow(Date.now());
    }, 0);
    const tick = setInterval(() => setNow(Date.now()), 60_000);
    return () => {
      clearTimeout(timer);
      clearInterval(tick);
    };
  }, []);
  useEffect(() => {
    if (editing) box.current?.select();
  }, [editing]);

  useEffect(() => {
    if (!menuFor) return;
    const close = () => setMenuFor(null);
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && close();
    document.addEventListener("click", close);
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("click", close);
      document.removeEventListener("keydown", onKey);
    };
  }, [menuFor]);

  // S6-4: a pin is kept on the server. Pins made before that lived in this browser only: they are moved once, then forgotten here.
  const togglePin = (c: ConversationSummary) => {
    setPinned(c.id, !c.pinned).then(() => onChanged?.()).catch(() => {});
  };

  const chooseStatus = (s: StatusFilter) => {
    setStatus(s);
    try {
      localStorage.setItem(FILTER_KEY, JSON.stringify({ status: s, time }));
    } catch {}
  };
  const chooseTime = (tm: TimeFilter) => {
    setTime(tm);
    try {
      localStorage.setItem(FILTER_KEY, JSON.stringify({ status, time: tm }));
    } catch {}
  };

  const archivedCount = useMemo(() => convs.filter((c) => c.archived).length, [convs]);
  const filtersOn = status !== "all" || time !== "all";
  // U3-4: the status and time filters are one click away, not always on screen; they open by themselves when a filter is set.
  const [filtersOpen, setFiltersOpen] = useState(false);

  const groups = useMemo<Group[]>(() => {
    const q = query.trim().toLowerCase();
    const rows = applyFilters(
      convs.filter((c) => !q || c.title.toLowerCase().includes(q)),
      runningId,
      { status, time, archived: archivedView, now },
    );
    if (view === "project") {
      // Every project is a section (even an empty one), holding its own sessions, newest first.
      return projects.map((p) => ({
        key: p.id,
        label: p.name,
        project: p,
        items: rows.filter((c) => (c.project_id ?? "quick") === p.id).sort((a, b) => b.updated - a.updated),
      }));
    }
    const out: Group[] = [];
    const add = (label: string, items: ConversationSummary[]) => items.length && out.push({ key: label, label, items });
    add("Pinned", rows.filter((c) => Boolean(c.pinned)));
    const rest = rows.filter((c) => !Boolean(c.pinned));
    for (const label of ["Today", "Yesterday", "Within 7 days", "Earlier"] as const) {
      add(label, rest.filter((c) => dayBucket(c.updated, now || c.updated * 1000) === label));
    }
    return out;
  }, [convs, query, now, view, projects, status, time, archivedView, runningId]);

  const shownCount = groups.reduce((n, g) => n + g.items.length, 0);

  const toggleCollapsed = (key: string) =>
    setCollapsed((prev) => {
      const next = new Set(prev);
      if (next.has(key)) next.delete(key);
      else next.add(key);
      try {
        localStorage.setItem(COLLAPSED_KEY, JSON.stringify([...next]));
      } catch {}
      return next;
    });

  const commit = (c: ConversationSummary) => {
    const title = draft.trim();
    setEditing(null);
    if (title && title !== c.title) onRename(c, title);
  };

  const togglePick = (id: string) =>
    setPicked((prev) => {
      const next = new Set(prev);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });

  const endSelecting = () => {
    setSelecting(false);
    setPicked(new Set());
  };

  const runBulk = (action: BulkAction) => {
    const items = convs.filter((c) => picked.has(c.id));
    if (!items.length || !onBulk) return;
    onBulk(action, items);
    setPicked(new Set());
  };

  if (hits) {
    if (hits.length === 0) return <p className="px-2 text-xs text-soft">{t("No sessions match this search")}</p>;
    const projectName = (pid: string) => {
      const p = projects.find((x) => x.id === pid);
      return p ? (p.default ? t(p.name) : p.name) : pid;
    };
    return (
      <ul className="space-y-1">
        {hits.map((h) => (
          <li key={h.id}>
            <button
              type="button"
              onClick={() => onOpen(h.id)}
              className={`w-full rounded-md px-2 py-1.5 text-left text-sm ${h.id === activeId ? "bg-accent-soft" : "hover:bg-card"}`}
            >
              <span className="block truncate">{h.title}</span>
              <span className="block truncate text-xs text-soft">
                {projectName(h.project_id)}
                {h.snippet ? ` · ${h.snippet}` : ""}
              </span>
            </button>
          </li>
        ))}
      </ul>
    );
  }

  const toolbar = (
    <div className="space-y-1.5 pb-1.5 text-xs">
      {(filtersOpen || filtersOn) && <div className="flex flex-wrap items-center gap-1.5">
        <select
          aria-label={t("Status filter")}
          value={status}
          onChange={(e) => isStatusFilter(e.target.value) && chooseStatus(e.target.value)}
          className="min-w-0 flex-1 rounded-md border border-line bg-card px-1.5 py-1 text-xs outline-none focus:border-accent"
        >
          {STATUS_FILTERS.map((s) => (
            <option key={s} value={s}>
              {t(STATUS_LABEL[s])}
            </option>
          ))}
        </select>
        <select
          aria-label={t("Time filter")}
          value={time}
          onChange={(e) => isTimeFilter(e.target.value) && chooseTime(e.target.value)}
          className="min-w-0 flex-1 rounded-md border border-line bg-card px-1.5 py-1 text-xs outline-none focus:border-accent"
        >
          {TIME_FILTERS.map((tm) => (
            <option key={tm} value={tm}>
              {t(TIME_LABEL[tm])}
            </option>
          ))}
        </select>
      </div>}
      <div className="flex items-center gap-1.5">
        <button
          type="button"
          aria-expanded={filtersOpen || filtersOn}
          onClick={() => setFiltersOpen((v) => !v)}
          className={`rounded-full border px-2 py-0.5 ${filtersOn ? "border-accent bg-accent-soft text-accent" : "border-line text-soft hover:border-accent"}`}
        >
          {t("Filter")}
          {filtersOn && " •"}
        </button>
        <button
          type="button"
          aria-pressed={archivedView}
          onClick={() => {
            setArchivedView((v) => !v);
            setPicked(new Set());
          }}
          className={`rounded-full border px-2 py-0.5 ${archivedView ? "border-accent bg-accent-soft text-accent" : "border-line text-soft hover:border-accent"}`}
        >
          {archivedView ? t("Back to active tasks") : t("Archived")}
          {archivedCount > 0 && ` (${archivedCount})`}
        </button>
        {(filtersOn || archivedView) && <span className="text-soft">{t("{n} shown", { n: shownCount })}</span>}
        <button
          type="button"
          aria-pressed={selecting}
          onClick={() => (selecting ? endSelecting() : setSelecting(true))}
          className="ml-auto rounded-md px-1.5 py-0.5 text-soft hover:text-accent"
        >
          {selecting ? t("Done selecting") : t("Select")}
        </button>
      </div>
      {selecting && (
        <div role="toolbar" aria-label={t("Bulk actions")} className="flex flex-wrap items-center gap-1.5 rounded-md bg-card px-2 py-1.5">
          <span className="text-soft">{t("{n} selected", { n: picked.size })}</span>
          <button type="button" onClick={() => setPicked(new Set(groups.flatMap((g) => g.items.map((c) => c.id))))} className="text-accent hover:underline">
            {t("All shown")}
          </button>
          <button type="button" onClick={() => setPicked(new Set())} className="text-soft hover:text-accent">
            {t("None")}
          </button>
          <span className="ml-auto flex items-center gap-2">
            <button
              type="button"
              disabled={picked.size === 0}
              onClick={() => runBulk(archivedView ? "restore" : "archive")}
              className="rounded-md border border-accent px-2 py-0.5 text-accent disabled:opacity-40"
            >
              {archivedView ? t("Restore") : t("Archive")}
            </button>
            <button type="button" disabled={picked.size === 0} onClick={() => runBulk("delete")} className="rounded-md border border-line px-2 py-0.5 text-warn disabled:opacity-40">
              {t("Delete")}
            </button>
          </span>
        </div>
      )}
    </div>
  );

  if (groups.length === 0) {
    const message = archivedView
      ? t("No archived tasks")
      : filtersOn
        ? t("No tasks match these filters")
        : convs.length
          ? t("No matching records")
          : t("No task history yet");
    return (
      <div className="space-y-2">
        {toolbar}
        <p className="px-2 text-xs text-soft">{message}</p>
      </div>
    );
  }

  return (
    <div className="space-y-2">
      {toolbar}
      {groups.map((g) => {
        const isOpen = !collapsed.has(g.key);
        return (
          <section key={g.key}>
            {g.project ? (
              <div className={`flex items-center gap-1 rounded-md px-1 py-1 ${activeProject === g.key ? "bg-accent-soft" : ""}`}>
                <button
                  type="button"
                  onClick={() => toggleCollapsed(g.key)}
                  aria-expanded={isOpen}
                  aria-label={isOpen ? t("Collapse project") : t("Expand project")}
                  className="w-4 shrink-0 text-xs text-soft"
                >
                  {isOpen ? "▾" : "▸"}
                </button>
                <button type="button" onClick={() => onSelectProject?.(g.key)} title={t("Make this the current project")} className="min-w-0 flex-1 truncate text-left text-xs font-medium">
                  {g.project.default ? t(g.label) : g.label}
                  <span className="ml-1 font-normal text-soft">({g.items.length})</span>
                </button>
                <Link href={`/project?id=${encodeURIComponent(g.key)}`} title={t("Open project page")} aria-label={t("Open project page")} className="shrink-0 px-1 text-xs text-soft hover:text-accent">
                  ↗
                </Link>
                {onNewInProject && (
                  <button type="button" onClick={() => onNewInProject(g.key)} title={t("New task in this project")} aria-label={t("New task in this project")} className="shrink-0 px-1 text-sm text-soft hover:text-accent">
                    ＋
                  </button>
                )}
              </div>
            ) : (
              <h4 className="px-2 pb-0.5 text-xs tracking-wider text-soft">{t(g.label)}</h4>
            )}
            {isOpen && (
              <ul className="space-y-0.5">
                {g.items.length === 0 && g.project && <li className="px-2 py-1 text-xs text-soft">{t("No sessions yet")}</li>}
                {g.items.map((c) => {
                  const kind = statusKind(c, runningId === c.id);
                  const checked = picked.has(c.id);
                  return (
                    <li
                      key={c.id}
                      className={`group relative flex items-center gap-1 rounded-md px-2 py-1.5 text-sm ${
                        checked ? "bg-accent-soft" : c.id === activeId ? "bg-accent-soft" : "hover:bg-card"
                      }`}
                    >
                      {selecting ? (
                        <input
                          type="checkbox"
                          checked={checked}
                          onChange={() => togglePick(c.id)}
                          aria-label={t("Select {title}", { title: c.title })}
                          className="h-3.5 w-3.5 shrink-0 accent-[var(--accent)]"
                        />
                      ) : kind === "running" ? (
                        <span className="pulse h-2 w-2 shrink-0 rounded-full bg-accent" title={t("Running")} />
                      ) : kind === "done" ? (
                        <span className="h-2 w-2 shrink-0 rounded-full bg-accent" title={t("Done")} />
                      ) : (
                        <span
                          className="h-2 w-2 shrink-0 rounded-full border border-soft"
                          title={kind === "failed" ? t("Error") : kind === "stopped" ? t("Stopped") : t("Not finished")}
                        />
                      )}
                      {editing === c.id ? (
                        <input
                          ref={box}
                          value={draft}
                          onChange={(e) => setDraft(e.target.value)}
                          onBlur={() => commit(c)}
                          onKeyDown={(e) => {
                            if (e.key === "Enter") commit(c);
                            if (e.key === "Escape") setEditing(null);
                          }}
                          aria-label={t("Conversation title")}
                          className="min-w-0 flex-1 rounded border border-accent bg-card px-1 py-0 text-sm outline-none"
                        />
                      ) : (
                        <button
                          type="button"
                          onClick={() => (selecting ? togglePick(c.id) : onOpen(c.id))}
                          onDoubleClick={() => {
                            if (selecting) return;
                            setDraft(c.title);
                            setEditing(c.id);
                          }}
                          title={`${c.title}\n${t("Double-click to rename")}`}
                          className={`min-w-0 flex-1 truncate text-left ${c.unread ? "font-semibold" : ""}`}
                          aria-label={c.unread ? `${c.title} (${t("new answer")})` : undefined}
                        >
                          <Highlight text={c.title} query={query} />
                        </button>
                      )}
                      {!selecting && (
                        <>
                          <span className="shrink-0 text-xs text-soft group-hover:hidden">{relativeTime(c.updated)}</span>
                          <button
                            type="button"
                            title={Boolean(c.pinned) ? t("Unpin") : t("Pin")}
                            aria-pressed={Boolean(c.pinned)}
                            onClick={() => togglePin(c)}
                            className={`text-xs ${Boolean(c.pinned) ? "text-accent" : "hidden text-soft group-hover:block"}`}
                          >
                            {Boolean(c.pinned) ? "★" : "☆"}
                          </button>
                          <button
                            type="button"
                            title={t("More: rename, move, archive, delete")}
                            aria-label={t("More actions")}
                            aria-haspopup="menu"
                            aria-expanded={menuFor === c.id}
                            onClick={(e) => {
                              e.stopPropagation();
                              setMoving(false);
                              setMenuFor((m) => (m === c.id ? null : c.id));
                            }}
                            className="hidden px-0.5 text-sm leading-none text-soft hover:text-accent group-hover:block"
                          >
                            ⋯
                          </button>
                        </>
                      )}
                      {menuFor === c.id && (
                        <div role="menu" onClick={(e) => e.stopPropagation()} className="absolute right-1 top-full z-30 mt-1 w-44 overflow-hidden rounded-xl border border-line bg-panel py-1 text-sm shadow-xl">
                          {!moving ? (
                            <>
                              <button
                                type="button"
                                role="menuitem"
                                className="block w-full px-3 py-1.5 text-left hover:bg-accent-soft"
                                onClick={() => {
                                  setMenuFor(null);
                                  setDraft(c.title);
                                  setEditing(c.id);
                                }}
                              >
                                {t("Rename")}
                              </button>
                              {onMove && projects.length > 1 && (
                                <button type="button" role="menuitem" className="flex w-full items-center justify-between px-3 py-1.5 text-left hover:bg-accent-soft" onClick={() => setMoving(true)}>
                                  {t("Move to… ")} <span className="text-soft">›</span>
                                </button>
                              )}
                              {onBulk && (
                                <button
                                  type="button"
                                  role="menuitem"
                                  className="block w-full px-3 py-1.5 text-left hover:bg-accent-soft"
                                  onClick={() => {
                                    setMenuFor(null);
                                    onBulk(c.archived ? "restore" : "archive", [c]);
                                  }}
                                >
                                  {c.archived ? t("Restore") : t("Archive")}
                                </button>
                              )}
                              <button
                                type="button"
                                role="menuitem"
                                className="block w-full px-3 py-1.5 text-left text-warn hover:bg-accent-soft"
                                onClick={() => {
                                  setMenuFor(null);
                                  onDelete(c);
                                }}
                              >
                                {t("Delete")}
                              </button>
                            </>
                          ) : (
                            <>
                              <button type="button" className="block w-full px-3 py-1 text-left text-xs text-soft hover:text-accent" onClick={() => setMoving(false)}>
                                {t("‹ Back")}
                              </button>
                              {projects.map((p) => (
                                <button
                                  key={p.id}
                                  type="button"
                                  role="menuitem"
                                  disabled={p.id === (c.project_id ?? "quick")}
                                  className="block w-full truncate px-3 py-1.5 text-left hover:bg-accent-soft disabled:opacity-40"
                                  onClick={() => {
                                    setMenuFor(null);
                                    onMove?.(c, p.id);
                                  }}
                                >
                                  {p.default ? t(p.name) : p.name}
                                </button>
                              ))}
                            </>
                          )}
                        </div>
                      )}
                    </li>
                  );
                })}
              </ul>
            )}
          </section>
        );
      })}
    </div>
  );
}
