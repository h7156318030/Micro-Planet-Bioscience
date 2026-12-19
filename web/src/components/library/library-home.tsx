"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import {
  getLibraries,
  getLibraryCategories,
  getLibraryPaths,
  getSites,
  kbItems,
  kbSearch,
  listLibraryTemplates,
  listPapers,
  syncLibraries,
  type FileLibrary,
  type KbItem,
  type LibraryCategory,
  type LibraryPaths,
} from "@/lib/api";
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
  const [hits, setHits] = useState<KbItem[] | null>(null);
  const [updated, setUpdated] = useState<Date | null>(null);
  const [refreshing, setRefreshing] = useState(false);
  const reading = useRef(false);
  const [dropNote, setDropNote] = useState<{ ok: boolean; text: string } | null>(null);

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
      kbSearch(q.trim())
        .then((r) => setHits(r.results))
        .catch(() => setHits([]));
    }, 300);
    return () => clearTimeout(id);
  }, [q]);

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
            <p className="text-sm text-soft">{t("Everything below, searched together. The agent looks in the session's own items first, then here.")}</p>
          </div>
          <span className="text-sm text-soft">{total === null ? "" : t("{n} items", { n: total })}</span>
        </div>
        <input
          value={q}
          onChange={(e) => setQ(e.target.value)}
          placeholder={t("Search the whole library")}
          aria-label={t("Search the whole library")}
          className="mt-3 w-full rounded-lg border border-line bg-paper px-3 py-2 text-sm outline-none focus:border-accent"
        />
        {hits && (
          <ul className="mt-3 space-y-1.5">
            {hits.length === 0 && <li className="text-sm text-soft">{t("No matching items.")}</li>}
            {hits.map((it) => (
              <li key={it.id} className="rounded-lg border border-line bg-paper px-3 py-2 text-sm">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="font-medium">{it.title}</span>
                  <span className="rounded bg-codebg px-1.5 py-px text-[11px] text-soft">{it.kind}</span>
                  <FileUseBadge id={it.id} />
                </div>
                {it.subtitle && <p className="truncate text-xs text-soft">{it.subtitle}</p>}
                {it.snippet && <p className="mt-0.5 line-clamp-2 text-xs text-ink-2">…{it.snippet}…</p>}
              </li>
            ))}
          </ul>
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
