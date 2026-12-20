"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import {
  getLibraries,
  getLibraryCategories,
  getLibraryPaths,
  getSites,
  kbItems,
  listLibraryTemplates,
  listPapers,
  syncLibraries,
  type FileLibrary,
  type LibraryCategory,
  type LibraryPaths,
} from "@/lib/api";
import {
  kbHybridSearch,
  kbMemoryTimeline,
  type HybridSearchHit,
  type MemoryTimelineResponse,
} from "@/lib/api/knowledge-v2";
import { FileUseBadge } from "@/components/library/use-badge";
import { categoryLabel } from "@/components/library/category-panel";
import { LibraryFolders } from "@/components/library/library-folders";
import { AutodiscoverPanel } from "@/components/library/autodiscover-panel";
import { SaveUrlForm } from "@/components/library/save-to-library";
import { TEMPLATES } from "@/lib/templates";
import { useI18n } from "@/lib/i18n";
import { DropOverlay, useLibraryDrop } from "@/components/library/use-library-drop";

type Card = { key: string; title: string; count: number; unit: string; hint: string; path?: string; onOpen: () => void };

/** How often the home reads the library again while it is open (a folder added, a file dropped into a folder in the file manager). It also reads it when the window comes back into view. */
const REFRESH_MS = 20000;

/** The library's home: the whole library (the main library) and the sub-libraries it is made of, each with what it holds and where it is kept, and one search over all of them. It keeps
 *  itself up to date: the counts and the list of folders are read again when the home opens, when the window is used again, every 20 seconds, and after a change made on this page. */
export function LibraryHome({ onPapers, onCategory, onSites, onTemplates }: { onPapers: () => void; onCategory: (id: string) => void; onSites: () => void; onTemplates: () => void }) {
  const { t } = useI18n();
  const [papers, setPapers] = useState<number | null>(null);
  const [categories, setCategories] = useState<LibraryCategory[]>([]);
  const [libs, setLibs] = useState<FileLibrary[]>([]);
  const [paths, setPaths] = useState<LibraryPaths | null>(null);
  const [sites, setSites] = useState<number | null>(null);
  const [mineTemplates, setMineTemplates] = useState<number | null>(null);
  const [total, setTotal] = useState<number | null>(null);
  const [q, setQ] = useState("");
  const [includeSuperseded, setIncludeSuperseded] = useState(false);
  const [hits, setHits] = useState<HybridSearchHit[] | null>(null);
  const [timelineOpen, setTimelineOpen] = useState(false);
  const [timeline, setTimeline] = useState<MemoryTimelineResponse | null>(null);
  const [timelineLoading, setTimelineLoading] = useState(false);
  const [updated, setUpdated] = useState<Date | null>(null);
  const [refreshing, setRefreshing] = useState(false);
  const reading = useRef(false);
  const [dropNote, setDropNote] = useState<{ ok: boolean; text: string } | null>(null);

  const loadTimeline = useCallback(async () => {
    setTimelineLoading(true);
    try {
      const r = await kbMemoryTimeline();
      setTimeline(r);
    } catch {
      setTimeline({ items: [], active: 0, superseded: 0 });
    } finally {
      setTimelineLoading(false);
    }
  }, []);

  // Reads everything the cards show. With `scan`, every folder is also read again from disk first (new files are indexed; this is cheap, unchanged files are skipped).
  const load = useCallback(async (scan: boolean) => {
    if (reading.current) return;
    reading.current = true;
    setRefreshing(true);
    try {
      if (scan) await syncLibraries().catch(() => undefined);
      await Promise.allSettled([
        listPapers().then((r) => setPapers(r.counts.all)),
        getLibraryCategories().then((r) => setCategories(r.categories)),
        getLibraries().then((r) => setLibs(r.libraries)),
        getLibraryPaths().then(setPaths),
        getSites().then((r) => setSites(r.sites.length)),
        listLibraryTemplates().then((r) => setMineTemplates(r.templates.length)),
        kbItems().then((r) => setTotal(r.counts.all)),
      ]);
      setUpdated(new Date());
    } finally {
      reading.current = false;
      setRefreshing(false);
    }
  }, []);

  useEffect(() => {
    const first = setTimeout(() => void load(true), 0);
    const every = setInterval(() => {
      if (document.visibilityState === "visible") void load(false);
    }, REFRESH_MS);
    const back = () => {
      if (document.visibilityState === "visible") void load(true);
    };
    window.addEventListener("focus", back);
    document.addEventListener("visibilitychange", back);
    return () => {
      clearTimeout(first);
      clearInterval(every);
      window.removeEventListener("focus", back);
      document.removeEventListener("visibilitychange", back);
    };
  }, [load]);

  useEffect(() => {
    if (!q.trim()) {
      setHits(null);
      return;
    }
    const id = setTimeout(() => {
      kbHybridSearch(q.trim(), includeSuperseded, 12)
        .then((r) => setHits(r.results))
        .catch(() => setHits([]));
    }, 300);
    return () => clearTimeout(id);
  }, [q, includeSuperseded]);

  useEffect(() => {
    if (timelineOpen && timeline === null) {
      void loadTimeline();
    }
  }, [timelineOpen, timeline, loadTimeline]);

  const pathOf = (id: string) => paths?.categories.find((c) => c.id === id)?.path ?? paths?.extras.find((c) => c.id === id)?.path;
  const cards: Card[] = [
    { key: "papers", title: t("Paper library"), count: papers ?? 0, unit: t("papers"), hint: t("The papers you saved, with reading status, notes and citations."), onOpen: onPapers },
    ...categories.map((c) => {
      const mine = libs.filter((l) => l.category === c.id);
      return {
        key: c.id,
        title: categoryLabel(c, t),
        count: mine.reduce((n, l) => n + (l.files ?? 0), 0),
        unit: t("files"),
        hint: t("{n} folders on this computer.", { n: mine.length }),
        path: pathOf(c.id),
        onOpen: () => onCategory(c.id),
      };
    }),
    { key: "sites", title: t("Important websites"), count: sites ?? 0, unit: t("sites"), hint: t("Sites worth coming back to, with what each is for."), path: pathOf("sites"), onOpen: onSites },
    {
      key: "research_templates",
      title: t("Research templates"),
      count: (mineTemplates ?? 0) + TEMPLATES.length,
      unit: t("templates"),
      hint: t("{n} of your own, and the built-in ones.", { n: mineTemplates ?? 0 }),
      path: pathOf("research_templates"),
      onOpen: onTemplates,
    },
  ];

  // Files dragged onto the home go into "Other materials" (open a category to drop into that one).
  const drop = useLibraryDrop("other", (r) => {
    setDropNote(r);
    void load(true);
  });

  return (
    <div className="relative space-y-6" {...drop.props}>
      <DropOverlay show={drop.over} label={t("Drop to add to {name}", { name: t("Other materials") })} />
      {dropNote && (
        <p role="status" className={`text-sm ${dropNote.ok ? "text-accent" : "text-warn"}`}>
          {dropNote.text}
        </p>
      )}
      <section className="rounded-2xl border border-line bg-card p-5">
        <div className="flex flex-wrap items-baseline justify-between gap-2">
          <div>
            <h2 className="font-serif text-xl font-semibold">{t("Main library")}</h2>
            <p className="text-sm text-soft">{t("Unified hybrid search across knowledge base documents and active memory notes.")}</p>
          </div>
          <div className="flex items-center gap-3">
            <span className="text-sm text-soft">{total === null ? "" : t("{n} items", { n: total })}</span>
            <button
              type="button"
              aria-expanded={timelineOpen}
              onClick={() => {
                const next = !timelineOpen;
                setTimelineOpen(next);
                if (next) void loadTimeline();
              }}
              className={`rounded-lg border px-2.5 py-1 text-xs transition-colors ${timelineOpen ? "border-accent bg-accent-soft text-accent" : "border-line text-soft hover:border-accent hover:text-ink"}`}
            >
              {t("Memory Timeline")}
              {timeline ? ` (${timeline.active}/${timeline.items.length})` : ""}
            </button>
          </div>
        </div>
        <div className="mt-3 flex flex-wrap items-center gap-2">
          <input
            value={q}
            onChange={(e) => setQ(e.target.value)}
            placeholder={t("Hybrid search across knowledge base & memory…")}
            aria-label={t("Search the whole library")}
            className="min-w-[14rem] flex-1 rounded-lg border border-line bg-paper px-3 py-2 text-sm outline-none focus:border-accent"
          />
          <label className="flex cursor-pointer items-center gap-1.5 text-xs text-soft">
            <input
              type="checkbox"
              checked={includeSuperseded}
              onChange={(e) => setIncludeSuperseded(e.target.checked)}
            />
            {t("Include superseded")}
          </label>
        </div>
        {hits && (
          <ul className="mt-3 space-y-1.5">
            {hits.length === 0 && <li className="text-sm text-soft">{t("No matching items.")}</li>}
            {hits.map((it) => {
              const isKb = it.source === "kb";
              const excerpt = it.snippet || it.text;
              return (
                <li key={`${it.source}:${it.id}`} className="rounded-lg border border-line bg-paper px-3 py-2 text-sm">
                  <div className="flex flex-wrap items-center gap-2">
                    <span
                      className={`rounded px-1.5 py-px text-[11px] font-medium ${
                        isKb ? "bg-sky-500/15 text-sky-600 dark:text-sky-400" : "bg-emerald-500/15 text-emerald-600 dark:text-emerald-400"
                      }`}
                    >
                      {isKb ? t("KB") : t("Memory")}
                    </span>
                    <span className="font-medium">{it.title}</span>
                    {it.kind && isKb && (
                      <span className="rounded bg-codebg px-1.5 py-px text-[11px] text-soft">{it.kind}</span>
                    )}
                    <span className="rounded bg-codebg px-1.5 py-px font-mono text-[11px] text-soft">
                      {it.score.toFixed(2)}
                    </span>
                    {!it.is_active && (
                      <span className="rounded bg-amber-500/15 px-1.5 py-px text-[11px] text-amber-600 dark:text-amber-400">
                        {t("Superseded")}
                      </span>
                    )}
                    {isKb && <FileUseBadge id={it.id} />}
                  </div>
                  {excerpt && <p className="mt-0.5 line-clamp-2 text-xs text-ink-2">{excerpt}</p>}
                </li>
              );
            })}
          </ul>
        )}
        {timelineOpen && (
          <div className="mt-4 rounded-xl border border-line bg-paper p-4">
            <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
              <div>
                <h3 className="text-sm font-medium">{t("Bi-Temporal Memory Timeline")}</h3>
                <p className="text-xs text-soft">
                  {timeline
                    ? t("{active} active · {superseded} superseded", { active: timeline.active, superseded: timeline.superseded })
                    : t("Loading…")}
                </p>
              </div>
              <button
                type="button"
                onClick={() => void loadTimeline()}
                disabled={timelineLoading}
                className="rounded-md border border-line px-2 py-0.5 text-xs text-soft hover:border-accent hover:text-ink disabled:opacity-50"
              >
                {timelineLoading ? t("Loading…") : t("Refresh")}
              </button>
            </div>
            {timeline && timeline.items.length === 0 ? (
              <p className="text-xs text-soft">{t("No memory notes recorded yet.")}</p>
            ) : (
              <ul className="max-h-72 space-y-2 overflow-y-auto pr-1">
                {(timeline?.items ?? []).map((item) => (
                  <li
                    key={item.id}
                    className={`rounded-lg border px-3 py-2 text-xs ${
                      item.is_active ? "border-line bg-card" : "border-line/60 bg-panel/60 opacity-75"
                    }`}
                  >
                    <div className="flex flex-wrap items-center gap-1.5">
                      <span
                        className={`rounded px-1.5 py-px text-[10px] font-medium ${
                          item.is_active
                            ? "bg-emerald-500/15 text-emerald-600 dark:text-emerald-400"
                            : "bg-amber-500/15 text-amber-600 dark:text-amber-400"
                        }`}
                      >
                        {item.is_active ? t("Active") : t("Superseded")}
                      </span>
                      <span className="rounded bg-codebg px-1.5 py-px text-[10px] text-soft">{item.category}</span>
                      {item.source && (
                        <span className="rounded bg-codebg px-1.5 py-px text-[10px] text-soft">{item.source}</span>
                      )}
                      {item.valid_from && (
                        <span className="ml-auto font-mono text-[10px] text-soft">{item.valid_from}</span>
                      )}
                    </div>
                    <p className="mt-1 text-ink">{item.text}</p>
                    {item.superseded_by && (
                      <p className="mt-0.5 font-mono text-[10px] text-soft">
                        {t("Superseded by {id}", { id: item.superseded_by })}
                      </p>
                    )}
                  </li>
                ))}
              </ul>
            )}
          </div>
        )}
      </section>

      <section>
        <div className="mb-2 flex items-center justify-between gap-2">
          <h2 className="text-sm font-medium text-soft">{t("Sub-libraries")}</h2>
          <span className="flex items-center gap-2 text-xs text-soft">
            {updated && <span>{t("Updated {time}", { time: updated.toLocaleTimeString() })}</span>}
            <button type="button" onClick={() => void load(true)} disabled={refreshing} className="rounded-md border border-line px-2 py-0.5 hover:border-accent disabled:opacity-50">
              {refreshing ? t("Reading…") : t("Refresh")}
            </button>
          </span>
        </div>
        <ul className="grid grid-cols-1 gap-3 sm:grid-cols-2 xl:grid-cols-3">
          {cards.map((c) => (
            <li key={c.key}>
              <button type="button" onClick={c.onOpen} className="h-full w-full rounded-xl border border-line bg-card p-4 text-left hover:border-accent">
                <div className="flex items-baseline justify-between gap-2">
                  <span className="font-medium">{c.title}</span>
                  <span className="text-sm text-soft">
                    {c.count} {c.unit}
                  </span>
                </div>
                <p className="mt-1 text-xs text-soft">{c.hint}</p>
                {c.path && (
                  <p className="mt-1 truncate font-mono text-[11px] text-soft" title={c.path}>
                    {c.path}
                  </p>
                )}
              </button>
            </li>
          ))}
        </ul>
      </section>

      <section className="rounded-2xl border border-line bg-card p-5">
        <h2 className="text-sm font-medium">{t("Save a web page or a regulation")}</h2>
        <p className="mb-3 mt-1 text-xs text-soft">
          {t("Paste the address of a page, a regulation or a PDF. It is kept with its address and date, attached files are saved with it, and the agent finds it with the library search. A regulator's site goes to Regulations.")}
        </p>
        <SaveUrlForm onDone={() => void load(false)} />
      </section>

      <AutodiscoverPanel onMounted={() => void load(false)} />

      <LibraryFolders onSaved={() => void load(false)} />
    </div>
  );
}
