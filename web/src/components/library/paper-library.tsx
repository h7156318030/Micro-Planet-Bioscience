"use client";

import { carriesFiles } from "@/lib/drop-files";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { PaperDetail, Stars, STATUS_LABEL } from "@/components/library/paper-detail";
import { StyleSearch, copyReferences, shortTitle, useCiteStyle, useCslStyles } from "@/components/library/cite-styles";
import { PaperImportCard, ZoteroPullCard } from "@/components/library/paper-library-tools";
import { PaperSettingsPanel } from "@/components/library/paper-settings-panel";
import {
  collectionPapers,
  deletePaper,
  dropPdf,
  importPdfLinks,
  type PdfLinkResult,
  fetchPaperPdf,
  getFulltextBatch,
  startFulltextBatch,
  type FullTextBatch,
  linkPaper,
  listCollections,
  listPapers,
  paperExportUrl,
  pushToZotero,
  savePapersBatch,
  DOC_TYPES,
  previewPapers,
  checkRetractions,
  verifyAuthors,
  completeDetails,
  type PaperPreview,
  unlinkPaper,
  updateCollection,
  updatePaper,
  uploadPaperPdf,
  type BatchResult,
  type Collection,
  type ExportFormat,
  type PaperCounts,
  type PaperPatch,
  type PaperScope,
  type PaperStatus,
  type SavedPaper,
} from "@/lib/api";
import { useI18n } from "@/lib/i18n";
import { FileUseBadge } from "@/components/library/use-badge";
import {
  authorLine,
  facets,
  filterPapers,
  filtersActive,
  mergeTags,
  nextSelection,
  NO_FILTERS,
  sortPapers,
  type Filters,
  type SortDir,
  type SortKey,
} from "@/lib/paper-table";
import { inputCls } from "@/components/settings/ui";

type StatusFilter = "" | PaperStatus;
const STATUS_TABS: { id: StatusFilter; label: string }[] = [
  { id: "", label: "All" },
  { id: "to_read", label: "To read" },
  { id: "reading", label: "Reading" },
  { id: "done", label: "Done" },
];
/** Files for another reference manager; a reference list in a style is offered beside them, in the style chosen. */
const EXPORTS: { id: ExportFormat; label: string }[] = [
  { id: "csv", label: "CSV (Excel)" },
  { id: "bibtex", label: "BibTeX" },
  { id: "ris", label: "RIS" },
  { id: "csl", label: "CSL-JSON" },
];
const STATUS_DOT: Record<PaperStatus, string> = { to_read: "bg-line", reading: "bg-amber-500", done: "bg-accent" };
const GRID =
  "grid grid-cols-[2rem_minmax(0,1fr)_3.5rem_4.5rem] lg:grid-cols-[2rem_minmax(0,2.4fr)_minmax(0,1.3fr)_3.5rem_4.5rem] xl:grid-cols-[2rem_5rem_minmax(0,2.4fr)_minmax(0,1.3fr)_3.5rem_minmax(0,1.2fr)_4.5rem]";
const SORT_KEY = "biomni.library.sort";

/** The scope the library is shown for: the whole library, one project, or one conversation. The page that holds it chooses it. */
export type Level = "all" | "project" | "conversation";

function readSort(): { key: SortKey; dir: SortDir } {
  try {
    const v = JSON.parse(localStorage.getItem(SORT_KEY) ?? "null");
    if (v && ["added", "title", "authors", "year", "journal", "rating", "status"].includes(v.key) && (v.dir === "asc" || v.dir === "desc")) return v;
  } catch {}
  return { key: "added", dir: "desc" };
}

function countsOf(rows: SavedPaper[]): PaperCounts {
  const c = { to_read: 0, reading: 0, done: 0, all: rows.length };
  for (const r of rows) c[r.status] += 1;
  return c;
}

/** Does a paper contain every word of the search? (Used for a collection, which the server lists whole.) */
function matches(p: SavedPaper, q: string): boolean {
  const hay = [p.title, p.authors, p.journal, p.year, p.doi, p.abstract, p.note, p.tags.join(" ")].join(" ").toLowerCase();
  return q
    .toLowerCase()
    .split(/\s+/)
    .filter(Boolean)
    .every((w) => hay.includes(w));
}

/**
 * The paper library as a reference manager shows it (EndNote, Zotero): a sortable table of references, a filter row, bulk actions on the selection,
 * and a detail pane for the paper chosen. A project or a conversation shows only its own papers; a collection shows the papers it holds.
 */
export function PaperLibrary({ level, refId, collectionId = "" }: { level: Level; refId: string; collectionId?: string }) {
  const { t } = useI18n();
  const [papers, setPapers] = useState<SavedPaper[] | null>(null);
  const [counts, setCounts] = useState<PaperCounts | null>(null);
  const [status, setStatus] = useState<StatusFilter>("");
  const [q, setQ] = useState("");
  const [typed, setTyped] = useState("");
  const [fulltext, setFulltext] = useState(false);
  const [sort, setSort] = useState<{ key: SortKey; dir: SortDir }>({ key: "added", dir: "desc" });
  const [filters, setFilters] = useState<Filters>(NO_FILTERS);
  const [selected, setSelected] = useState<Set<string>>(new Set());
  const [anchor, setAnchor] = useState<string | null>(null);
  const [activeId, setActiveId] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const [panel, setPanel] = useState<"" | "add" | "settings">("");
  const [addTab, setAddTab] = useState<"ids" | "file" | "zotero">("ids");
  const [menu, setMenu] = useState<"" | "more" | "cite" | "export" | "collect">("");
  const [batch, setBatch] = useState("");
  const [batchResults, setBatchResults] = useState<BatchResult[] | null>(null);
  // What the identifiers typed would add, shown before anything is saved; the ones ticked are saved.
  const [preview, setPreview] = useState<PaperPreview[] | null>(null);
  const [previewPick, setPreviewPick] = useState<Set<string>>(new Set());
  const [collections, setCollections] = useState<Collection[]>([]);
  const [tagText, setTagText] = useState("");
  const tableRef = useRef<HTMLDivElement>(null);
  const { engine, common, reload: reloadStyles } = useCslStyles();
  const [citeStyle, setCiteStyle] = useCiteStyle();
  const styleName = [...common].find((c) => c.id === citeStyle) ? shortTitle(common.find((c) => c.id === citeStyle)!) : citeStyle;
  /** The reference list in the style chosen, as a text file (the export menus). */
  const listFormat = (engine ? `csl:${citeStyle}` : citeStyle) as ExportFormat;

  const scope: PaperScope = level === "all" || !refId ? null : { level, ref_id: refId };
  const failed = (e: unknown) => setMsg({ ok: false, text: e instanceof Error ? e.message : String(e) });

  useEffect(() => {
    const timer = setTimeout(() => setSort(readSort()), 0); // the clock and the storage are read after mount
    return () => clearTimeout(timer);
  }, []);
  useEffect(() => {
    const timer = setTimeout(() => setQ(typed), 250);
    return () => clearTimeout(timer);
  }, [typed]);

  const load = useCallback(() => {
    const done = (rows: SavedPaper[], c: PaperCounts) => {
      setPapers(rows);
      setCounts(c);
    };
    if (collectionId) {
      collectionPapers(collectionId)
        .then((r) => {
          const all = r.papers;
          const shown = all.filter((p) => (!status || p.status === status) && (!q.trim() || matches(p, q)));
          done(shown, countsOf(all));
        })
        .catch(failed);
      return;
    }
    listPapers(status, q, scope, fulltext)
      .then((r) => done(r.papers, r.counts))
      .catch(failed);
    // level and refId are the scope; scope is derived from them
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [status, q, fulltext, level, refId, collectionId]);

  useEffect(() => {
    const timer = setTimeout(load, 0);
    return () => clearTimeout(timer);
  }, [load]);
  useEffect(() => {
    listCollections().then((r) => setCollections(r.collections)).catch(() => {});
  }, [collectionId]);

  const choose = (key: SortKey) => {
    const next: { key: SortKey; dir: SortDir } = sort.key === key ? { key, dir: sort.dir === "asc" ? "desc" : "asc" } : { key, dir: key === "added" || key === "rating" || key === "year" ? "desc" : "asc" };
    setSort(next);
    try {
      localStorage.setItem(SORT_KEY, JSON.stringify(next));
    } catch {}
  };

  const facetOf = useMemo(() => facets(papers ?? []), [papers]);
  const shown = useMemo(() => sortPapers(filterPapers(papers ?? [], filters), sort.key, sort.dir), [papers, filters, sort]);
  const order = useMemo(() => shown.map((p) => p.id), [shown]);
  const active = shown.find((p) => p.id === activeId) ?? null;
  const picked = shown.filter((p) => selected.has(p.id));
  const pickedIds = picked.map((p) => p.id);

  const click = (e: React.MouseEvent, id: string) => {
    const next = nextSelection(order, selected, anchor, id, { ctrl: e.ctrlKey || e.metaKey, shift: e.shiftKey });
    setSelected(next);
    if (!e.shiftKey) setAnchor(id);
    setActiveId(id);
  };
  const toggle = (id: string) => {
    setSelected((s) => {
      const next = new Set(s);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
    setAnchor(id);
  };
  // What was selected or opened may be gone after a reload (removed, or no longer matching), so the selection is read through the list shown.
  const toggleAll = () => setSelected(picked.length === order.length ? new Set() : new Set(order));

  const onKey = (e: React.KeyboardEvent) => {
    if (e.key !== "ArrowDown" && e.key !== "ArrowUp") return;
    if ((e.target as HTMLElement).closest("input, textarea, select")) return;
    e.preventDefault();
    const at = activeId ? order.indexOf(activeId) : -1;
    const to = order[Math.max(0, Math.min(order.length - 1, at + (e.key === "ArrowDown" ? 1 : -1)))];
    if (!to) return;
    setActiveId(to);
    setAnchor(to);
    setSelected(e.shiftKey && anchor ? nextSelection(order, selected, anchor, to, { ctrl: false, shift: true }) : new Set([to]));
    tableRef.current?.querySelector(`[data-id="${to}"]`)?.scrollIntoView({ block: "nearest" });
  };

  const change = (id: string, patch: PaperPatch) => updatePaper(id, patch).then(() => load());

  /** One call per selected paper, one after another; the first error stops the run and is shown. */
  const forEach = async (ids: string[], what: (id: string) => Promise<unknown>, done: string) => {
    setBusy(true);
    setMsg(null);
    try {
      for (const id of ids) await what(id);
      setMsg({ ok: true, text: done });
    } catch (e) {
      failed(e);
    } finally {
      setBusy(false);
      load();
    }
  };

  const setStatusOfSelected = (st: PaperStatus) => forEach(pickedIds, (id) => updatePaper(id, { status: st }), t("Status set for {n} papers.", { n: pickedIds.length }));
  const addTagToSelected = () => {
    const text = tagText.trim();
    if (!text) return;
    const byId = new Map(picked.map((p) => [p.id, p]));
    setTagText("");
    forEach(pickedIds, (id) => updatePaper(id, { tags: mergeTags(byId.get(id)?.tags ?? [], text) }), t("Tags added to {n} papers.", { n: pickedIds.length }));
  };
  const rateSelected = (n: number) => forEach(pickedIds, (id) => updatePaper(id, { rating: n }), t("Rating set for {n} papers.", { n: pickedIds.length }));
  const trashSelected = () => {
    if (!window.confirm(t("Move {n} papers to the trash? You can restore them from the Trash.", { n: pickedIds.length }))) return;
    forEach(pickedIds, (id) => deletePaper(id), t("{n} papers moved to the trash.", { n: pickedIds.length })).then(() => setSelected(new Set()));
  };
  const addToCollection = (c: Collection) => {
    setMenu("");
    setBusy(true);
    updateCollection(c.id, { paper_ids: [...new Set([...c.paper_ids, ...pickedIds])] })
      .then(() => {
        setMsg({ ok: true, text: t("{n} papers added to “{name}”.", { n: pickedIds.length, name: c.name }) });
        listCollections().then((r) => setCollections(r.collections)).catch(() => {});
      })
      .catch(failed)
      .finally(() => setBusy(false));
  };
  const removeFromCollection = () => {
    const c = collections.find((x) => x.id === collectionId);
    if (!c) return;
    setBusy(true);
    updateCollection(c.id, { paper_ids: c.paper_ids.filter((id) => !selected.has(id)) })
      .then(() => {
        setMsg({ ok: true, text: t("{n} papers taken out of this collection. They stay in the library.", { n: pickedIds.length }) });
        setSelected(new Set());
        listCollections().then((r) => setCollections(r.collections)).catch(() => {});
      })
      .catch(failed)
      .finally(() => {
        setBusy(false);
        load();
      });
  };
  const copyCitations = (style: string) => {
    setMenu("");
    setCiteStyle(style);
    const ids = pickedIds.length ? pickedIds : active ? [active.id] : [];
    const label = common.find((c) => c.id === style);
    copyReferences(ids, style, engine)
      .then(() => setMsg({ ok: true, text: t("{n} references copied ({style}).", { n: ids.length, style: label ? shortTitle(label) : style }) }))
      .catch((e) => failed(e));
  };
  // Full text for every paper that lacks it: started here, done in the background by the server; progress is read every two seconds.
  const [ftBatch, setFtBatch] = useState<FullTextBatch | null>(null);
  // Full-text addresses the person pastes: each is downloaded here and attached to its paper.
  const [linksOpen, setLinksOpen] = useState(false);
  const [linksText, setLinksText] = useState("");
  const [linksBusy, setLinksBusy] = useState(false);
  const [linkResults, setLinkResults] = useState<PdfLinkResult[]>([]);
  const sendLinks = () => {
    setLinksBusy(true);
    setLinkResults([]);
    importPdfLinks(linksText)
      .then((r) => {
        setLinkResults(r.results);
        if (r.results.every((x) => x.status !== "error")) setLinksText("");
        load();
      })
      .catch(failed)
      .finally(() => setLinksBusy(false));
  };
  const [pdfOver, setPdfOver] = useState(false);
  useEffect(() => {
    let alive = true;
    const read = () =>
      getFulltextBatch()
        .then((b) => {
          if (!alive) return;
          setFtBatch((prev) => {
            if (prev?.running && !b.running) setTimeout(load, 0); // it just finished: the list shows what was found
            return b;
          });
        })
        .catch(() => undefined);
    const first = setTimeout(read, 0);
    const timer = setInterval(read, ftBatch?.running ? 2000 : 15000);
    return () => {
      alive = false;
      clearTimeout(first);
      clearInterval(timer);
    };
  }, [ftBatch?.running, load]);
  const startBatch = () => startFulltextBatch().then(setFtBatch).catch(failed);
  // PDFs dragged onto the library: each goes to its paper (or adds the paper from the DOI in it).
  const dropPdfs = async (files: File[]) => {
    const pdfs = files.filter((f) => /\.pdf$/i.test(f.name));
    if (pdfs.length === 0) return;
    setBusy(true);
    const count = { attached: 0, created: 0, has_pdf: 0, unmatched: 0, error: 0 };
    for (const f of pdfs) {
      try {
        count[(await dropPdf(f)).status] += 1;
      } catch {
        count.error += 1;
      }
    }
    setBusy(false);
    setMsg({
      ok: count.unmatched + count.error === 0,
      text: [
        count.attached ? t("{n} attached to their papers", { n: count.attached }) : "",
        count.created ? t("{n} papers added", { n: count.created }) : "",
        count.has_pdf ? t("{n} papers already had a PDF", { n: count.has_pdf }) : "",
        count.unmatched ? t("{n} matched no paper and carry no DOI", { n: count.unmatched }) : "",
        count.error ? t("{n} failed", { n: count.error }) : "",
      ].filter(Boolean).join(" · "),
    });
    load();
  };
  const findFullText = async (ids: string[]) => {
    const todo = (papers ?? []).filter((p) => ids.includes(p.id) && !p.has_pdf);
    if (todo.length === 0) {
      setMsg({ ok: true, text: t("Every one of these papers already has its full text.") });
      return;
    }
    setBusy(true);
    let got = 0;
    for (let i = 0; i < todo.length; i++) {
      setMsg({ ok: true, text: t("Looking for full text: {i} of {n}…", { i: i + 1, n: todo.length }) });
      try {
        if ((await fetchPaperPdf(todo[i].id)).ok) got++;
      } catch {}
    }
    setBusy(false);
    setMsg({ ok: true, text: t("Full text found for {got} of {n} papers.", { got, n: todo.length }) });
    load();
  };
  const pushSome = (ids: string[]) => {
    const todo = (papers ?? []).filter((p) => ids.includes(p.id) && !p.zotero_key).map((p) => p.id);
    if (todo.length === 0) {
      setMsg({ ok: true, text: t("Nothing to push: these papers are already in Zotero.") });
      return;
    }
    setBusy(true);
    pushToZotero({ paper_ids: todo })
      .then((r) => setMsg({ ok: r.pushed > 0, text: t("{n} pushed to Zotero.", { n: r.pushed }) }))
      .catch(failed)
      .finally(() => {
        setBusy(false);
        load();
      });
  };

  /** Step one: look the identifiers up and show what would be saved. */
  const addBatch = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!batch.trim()) return;
    setBusy(true);
    setMsg(null);
    setBatchResults(null);
    try {
      const r = await previewPapers(batch);
      setPreview(r.items);
      setPreviewPick(new Set(r.items.filter((i) => i.ok && !i.existing).map((i) => i.identifier)));
    } catch (err) {
      failed(err);
    } finally {
      setBusy(false);
    }
  };
  /** Step two: save the ones the user left ticked. */
  const saveFromPreview = async () => {
    const wanted = (preview ?? []).filter((i) => previewPick.has(i.identifier)).map((i) => i.identifier);
    if (wanted.length === 0) return;
    setBusy(true);
    try {
      const r = await savePapersBatch(wanted.join("\n"), level === "conversation" ? refId : "", level === "project" ? refId : "");
      setBatchResults(r.results);
      setMsg({ ok: true, text: t("{n} added.", { n: r.added }) });
      setPreview(null);
      setBatch("");
      load();
    } catch (err) {
      failed(err);
    } finally {
      setBusy(false);
    }
  };

  /** Ask Crossref about retractions, a few papers per call (each is a lookup), and say what turned up. */
  const checkSome = async (ids: string[]) => {
    const todo = (papers ?? []).filter((p) => ids.includes(p.id) && p.doi).map((p) => p.id);
    if (todo.length === 0) {
      setMsg({ ok: true, text: t("None of these papers has a DOI to check.") });
      return;
    }
    setBusy(true);
    let bad = 0;
    let concern = 0;
    let corrected = 0;
    let failedCount = 0;
    try {
      for (let i = 0; i < todo.length; i += 40) {
        setMsg({ ok: true, text: t("Checking for retractions: {i} of {n}…", { i: Math.min(i + 40, todo.length), n: todo.length }) });
        const r = await checkRetractions(todo.slice(i, i + 40));
        for (const x of r.results) {
          if (x.status === "failed") failedCount++;
          else if (x.state === "retracted") bad++;
          else if (x.state === "concern") concern++;
          else if (x.state === "corrected") corrected++;
        }
      }
      setMsg({
        ok: bad === 0 && failedCount === 0,
        text: t("{n} checked: {bad} retracted, {concern} under concern, {corrected} corrected, {failed} could not be checked.", { n: todo.length, bad, concern, corrected, failed: failedCount }),
      });
    } catch (err) {
      failed(err);
    } finally {
      setBusy(false);
      load();
    }
  };
  /** Fill in missing abstracts, volumes, pages… from the DOI or PMID, a few papers per call. */
  const fillSome = async (ids: string[]) => {
    const todo = (papers ?? []).filter((p) => ids.includes(p.id) && (p.doi || p.key.startsWith("pmid:")) && (!p.abstract || !p.volume || !p.pages || !p.issue)).map((p) => p.id);
    if (todo.length === 0) {
      setMsg({ ok: true, text: t("These papers have no missing details that a DOI or PMID could fill in.") });
      return;
    }
    setBusy(true);
    let updated = 0;
    try {
      for (let i = 0; i < todo.length; i += 30) {
        setMsg({ ok: true, text: t("Filling in details: {i} of {n}…", { i: Math.min(i + 30, todo.length), n: todo.length }) });
        const r = await completeDetails(todo.slice(i, i + 30));
        updated += r.results.filter((x) => x.status === "updated").length;
      }
      setMsg({ ok: true, text: t("Details added to {u} of {n} papers.", { u: updated, n: todo.length }) });
    } catch (err) {
      failed(err);
    } finally {
      setBusy(false);
      load();
    }
  };
  const verifyOne = (id: string) => {
    setBusy(true);
    verifyAuthors([id])
      .then((r) => setMsg({ ok: r.results[0]?.status === "updated", text: r.results[0]?.message ?? "" }))
      .catch(failed)
      .finally(() => {
        setBusy(false);
        load();
      });
  };

  const removeOne = (id: string) => {
    if (!window.confirm(t("Move this paper to the trash? You can restore it from the Trash."))) return;
    deletePaper(id).then(() => load()).catch(failed);
  };
  const fetchOne = (id: string) => {
    setBusy(true);
    fetchPaperPdf(id)
      .then((r) => setMsg({ ok: r.ok, text: r.message }))
      .catch(failed)
      .finally(() => {
        setBusy(false);
        load();
      });
  };
  const uploadOne = (id: string, file: File | undefined) => {
    if (!file) return;
    setBusy(true);
    uploadPaperPdf(id, file)
      .then(() => setMsg({ ok: true, text: t("PDF saved.") }))
      .catch(failed)
      .finally(() => {
        setBusy(false);
        load();
      });
  };
  const pushOne = (id: string) => {
    setBusy(true);
    pushToZotero({ paper_ids: [id] })
      .then((r) => setMsg({ ok: r.results[0]?.status !== "failed", text: r.results[0]?.message ?? "" }))
      .catch(failed)
      .finally(() => {
        setBusy(false);
        load();
      });
  };

  const head = (key: SortKey, label: string, cls = "") => (
    <button
      type="button"
      role="columnheader"
      aria-sort={sort.key === key ? (sort.dir === "asc" ? "ascending" : "descending") : "none"}
      onClick={() => choose(key)}
      className={`flex items-center gap-1 truncate px-2 py-1.5 text-left text-xs font-medium ${sort.key === key ? "text-ink" : "text-soft hover:text-ink"} ${cls}`}
    >
      <span className="truncate">{t(label)}</span>
      {sort.key === key && <span aria-hidden="true">{sort.dir === "asc" ? "▲" : "▼"}</span>}
    </button>
  );

  const menuBtn = (id: typeof menu, label: string, disabled = false) => (
    <button
      type="button"
      disabled={disabled}
      aria-expanded={menu === id}
      onClick={() => setMenu((m) => (m === id ? "" : id))}
      className="rounded-md border border-line px-2.5 py-1 text-xs hover:border-accent disabled:opacity-40"
    >
      {label} ▾
    </button>
  );
  const popup = "absolute left-0 top-full z-30 mt-1 min-w-[10rem] overflow-hidden rounded-lg border border-line bg-panel py-1 text-sm shadow-xl";
  const noFiltersShown = !filtersActive(filters);

  return (
    <div
      className="relative flex min-h-0 flex-1 flex-col"
      onClick={() => menu && setMenu("")}
      onDragEnter={(e) => {
        if (carriesFiles(e.dataTransfer)) {
          e.preventDefault();
          setPdfOver(true);
        }
      }}
      onDragOver={(e) => carriesFiles(e.dataTransfer) && e.preventDefault()}
      onDragLeave={(e) => {
        if (e.currentTarget === e.target) setPdfOver(false);
      }}
      onDrop={(e) => {
        if (!carriesFiles(e.dataTransfer)) return;
        e.preventDefault();
        setPdfOver(false);
        void dropPdfs([...e.dataTransfer.files]);
      }}
    >
      {pdfOver && (
        <div className="pointer-events-none absolute inset-0 z-30 grid place-items-center rounded-lg border-2 border-dashed border-accent bg-accent-soft/70 text-lg font-medium text-accent" role="status">
          {t("Drop PDFs to attach them to their papers")}
        </div>
      )}
      <div className="flex flex-wrap items-center gap-2">
        <div className="flex min-w-[12rem] flex-1 items-center rounded-lg border border-line bg-card focus-within:border-accent">
          <input
            value={typed}
            onChange={(e) => setTyped(e.target.value)}
            placeholder={fulltext ? t("Search titles, abstracts, notes and saved full text…") : t("Search title, authors, journal, year, DOI, tags or abstract…")}
            aria-label={t("Search the paper library")}
            className="min-w-0 flex-1 bg-transparent px-3 py-1.5 text-sm outline-none"
          />
          <label className="flex shrink-0 cursor-pointer items-center gap-1 border-l border-line px-2.5 text-xs text-soft" title={t("Also search the notes and the full text of saved papers")}>
            <input type="checkbox" checked={fulltext} onChange={(e) => setFulltext(e.target.checked)} />
            {t("Full text")}
          </label>
        </div>
        <div role="tablist" aria-label={t("Reading status")} className="flex gap-1 rounded-lg bg-codebg p-1">
          {STATUS_TABS.map((f) => (
            <button
              key={f.id || "all"}
              type="button"
              role="tab"
              aria-selected={status === f.id}
              onClick={() => setStatus(f.id)}
              className={`rounded-md px-2.5 py-1 text-sm ${status === f.id ? "bg-panel font-medium text-ink shadow-sm" : "text-soft hover:text-ink"}`}
            >
              {t(f.label)} <span className="text-xs text-soft">{counts ? (f.id ? counts[f.id] : counts.all) : "…"}</span>
            </button>
          ))}
        </div>
        <button type="button" onClick={() => setPanel((p) => (p === "add" ? "" : "add"))} aria-expanded={panel === "add"} className="rounded-lg bg-accent px-3 py-1.5 text-sm text-white dark:text-black">
          ＋ {t("Add papers")}
        </button>
        <div className="relative" onClick={(e) => e.stopPropagation()}>
          <button type="button" onClick={() => setMenu((m) => (m === "more" ? "" : "more"))} aria-expanded={menu === "more"} aria-label={t("More")} title={t("More")} className="grid size-9 place-items-center rounded-lg border border-line bg-card text-soft hover:border-accent hover:text-ink">
            ⋯
          </button>
          {menu === "more" && (
            <div role="menu" className="absolute right-0 z-30 mt-1 w-64 overflow-hidden rounded-lg border border-line bg-panel py-1 text-sm shadow-xl">
              <p className="px-3 pb-1 pt-1.5 text-xs text-soft">{t("Export this list:")}</p>
              <div className="flex flex-wrap gap-1 px-3 pb-2">
                {EXPORTS.map((f) => (
                  <a key={f.id} href={paperExportUrl(f.id, status, scope, order)} onClick={() => setMenu("")} className="rounded-md border border-line px-2 py-0.5 text-xs hover:border-accent hover:text-ink">
                    {f.label}
                  </a>
                ))}
                <a href={paperExportUrl(listFormat, status, scope, order)} onClick={() => setMenu("")} className="rounded-md border border-line px-2 py-0.5 text-xs hover:border-accent hover:text-ink">
                  {t("Reference list ({style})", { style: styleName })}
                </a>
              </div>
              <div className="my-1 border-t border-line" />
              <button type="button" role="menuitem" disabled={busy || order.length === 0} onClick={() => { setMenu(""); findFullText(order); }} className="block w-full px-3 py-1.5 text-left hover:bg-card disabled:opacity-40">
                {t("Find full text for this list")}
              </button>
              <button type="button" role="menuitem" disabled={busy || order.length === 0} onClick={() => { setMenu(""); fillSome(order); }} className="block w-full px-3 py-1.5 text-left hover:bg-card disabled:opacity-40">
                {t("Fill in missing details for this list")}
              </button>
              <button type="button" role="menuitem" disabled={busy || order.length === 0} onClick={() => { setMenu(""); checkSome(order); }} className="block w-full px-3 py-1.5 text-left hover:bg-card disabled:opacity-40">
                {t("Check this list for retractions")}
              </button>
              <button type="button" role="menuitem" disabled={busy || order.length === 0} onClick={() => { setMenu(""); pushSome(order); }} className="block w-full px-3 py-1.5 text-left hover:bg-card disabled:opacity-40">
                {t("Push this list to Zotero")}
              </button>
              <div className="my-1 border-t border-line" />
              <button type="button" role="menuitem" onClick={() => { setMenu(""); setPanel((p) => (p === "settings" ? "" : "settings")); }} className="block w-full px-3 py-1.5 text-left hover:bg-card">
                {panel === "settings" ? t("Hide settings") : t("Paper settings")}
              </button>
            </div>
          )}
        </div>
      </div>

      {panel === "add" && (
        <section className="mt-3 rounded-xl border border-line bg-panel p-3">
          <div role="tablist" aria-label={t("Add papers")} className="mb-3 flex gap-1 border-b border-line">
            {([["ids", "By PMID or DOI"], ["file", "From a file"], ["zotero", "From Zotero"]] as const).map(([id, label]) => (
              <button
                key={id}
                type="button"
                role="tab"
                aria-selected={addTab === id}
                onClick={() => setAddTab(id)}
                className={`-mb-px border-b-2 px-3 py-1.5 text-sm ${addTab === id ? "border-accent font-medium text-ink" : "border-transparent text-soft hover:text-ink"}`}
              >
                {t(label)}
              </button>
            ))}
          </div>
          {addTab === "ids" && (
            <form onSubmit={addBatch} className="space-y-2">
              <textarea
                className={`${inputCls} min-h-[4.5rem] font-mono text-xs`}
                value={batch}
                onChange={(e) => setBatch(e.target.value)}
                placeholder={t("One PMID, DOI or link per line, for example:\n38412345\n10.1038/s41586-020-2649-2")}
                aria-label={t("PMIDs, DOIs or links")}
              />
              <div className="flex flex-wrap items-center gap-2">
                <button type="submit" disabled={busy || !batch.trim()} className="rounded-md bg-accent px-3 py-1.5 text-sm text-white disabled:opacity-40 dark:text-black">
                  {busy && !preview ? t("Looking up…") : t("Look up")}
                </button>
                <span className="text-xs text-soft">{t("You see what would be saved first; nothing is added until you confirm.")}</span>
                {level !== "all" && !refId && <span className="text-xs text-soft">{t("Choose a project or conversation above to link them there.")}</span>}
              </div>
              {preview && (
                <div className="rounded-lg border border-line bg-card">
                  <ul className="max-h-64 divide-y divide-line overflow-y-auto text-sm">
                    {preview.map((i) => (
                      <li key={i.identifier} className="flex items-start gap-2.5 px-3 py-2">
                        <input
                          type="checkbox"
                          className="mt-1"
                          aria-label={i.identifier}
                          disabled={!i.ok || Boolean(i.existing)}
                          checked={previewPick.has(i.identifier)}
                          onChange={(e) =>
                            setPreviewPick((s) => {
                              const n = new Set(s);
                              if (e.target.checked) n.add(i.identifier);
                              else n.delete(i.identifier);
                              return n;
                            })
                          }
                        />
                        <div className="min-w-0 flex-1">
                          {i.ok ? (
                            <>
                              <p className="font-medium leading-snug">{i.title || i.identifier}</p>
                              <p className="truncate text-xs text-soft">{[i.authors, i.journal, i.year].filter(Boolean).join(" · ")}</p>
                            </>
                          ) : (
                            <p className="text-warn">
                              <span className="font-mono text-xs">{i.identifier}</span> — {t(i.error || "Could not be looked up.")}
                            </p>
                          )}
                        </div>
                        {i.existing && <span className="shrink-0 rounded-full bg-codebg px-2 py-0.5 text-xs text-soft">{t("already in the library")}</span>}
                      </li>
                    ))}
                  </ul>
                  <div className="flex flex-wrap items-center gap-2 border-t border-line px-3 py-2">
                    <button type="button" disabled={busy || previewPick.size === 0} onClick={saveFromPreview} className="rounded-md bg-accent px-3 py-1.5 text-sm text-white disabled:opacity-40 dark:text-black">
                      {t("Add {n} papers", { n: previewPick.size })}
                    </button>
                    <button type="button" onClick={() => setPreview(null)} className="rounded-md border border-line px-3 py-1.5 text-sm hover:border-accent">
                      {t("Cancel")}
                    </button>
                  </div>
                </div>
              )}
              {batchResults && batchResults.length > 0 && (
                <ul className="max-h-32 space-y-1 overflow-y-auto text-xs">
                  {batchResults.map((r, i) => (
                    <li key={`${r.identifier}-${i}`} className={r.status === "error" ? "text-warn" : "text-soft"}>
                      <span className="font-mono">{r.identifier}</span> — {r.status === "error" ? r.error : r.status === "existed" ? t("already in the library") : r.paper?.title || t("added")}
                    </li>
                  ))}
                </ul>
              )}
            </form>
          )}
          {addTab === "file" && <PaperImportCard onDone={load} projectId={level === "project" ? refId : ""} />}
          {addTab === "zotero" && <ZoteroPullCard onDone={load} onOpenSettings={() => setPanel("settings")} projectId={level === "project" ? refId : ""} />}
        </section>
      )}
      {panel === "settings" && <PaperSettingsPanel onSaved={load} />}

      <div className="mt-2 flex flex-wrap items-center gap-2 text-xs">
        <select aria-label={t("Tag")} className={`${inputCls} !w-auto !py-1 text-xs`} value={filters.tag} onChange={(e) => setFilters({ ...filters, tag: e.target.value })}>
          <option value="">{t("Any tag")}</option>
          {facetOf.tags.map((f) => (
            <option key={f.value} value={f.value}>
              {f.value} ({f.count})
            </option>
          ))}
        </select>
        <select aria-label={t("Year")} className={`${inputCls} !w-auto !py-1 text-xs`} value={filters.year} onChange={(e) => setFilters({ ...filters, year: e.target.value })}>
          <option value="">{t("Any year")}</option>
          {facetOf.years.map((f) => (
            <option key={f.value} value={f.value}>
              {f.value} ({f.count})
            </option>
          ))}
        </select>
        <select aria-label={t("Journal")} className={`${inputCls} !w-auto max-w-[14rem] !py-1 text-xs`} value={filters.journal} onChange={(e) => setFilters({ ...filters, journal: e.target.value })}>
          <option value="">{t("Any journal")}</option>
          {facetOf.journals.map((f) => (
            <option key={f.value} value={f.value}>
              {f.value} ({f.count})
            </option>
          ))}
        </select>
        <select aria-label={t("Rating")} className={`${inputCls} !w-auto !py-1 text-xs`} value={filters.minRating} onChange={(e) => setFilters({ ...filters, minRating: Number(e.target.value) })}>
          <option value={0}>{t("Any rating")}</option>
          {[5, 4, 3, 2, 1].map((n) => (
            <option key={n} value={n}>
              {"★".repeat(n)} {t("and up")}
            </option>
          ))}
        </select>
        <label className="flex items-center gap-1 text-soft">
          <input type="checkbox" checked={filters.pdfOnly} onChange={(e) => setFilters({ ...filters, pdfOnly: e.target.checked })} />
          {t("With full text")}
        </label>
        {!noFiltersShown && (
          <button type="button" onClick={() => setFilters(NO_FILTERS)} className="text-accent hover:underline">
            {t("Clear filters")}
          </button>
        )}
        <span className="ml-auto text-soft" aria-live="polite">
          {papers ? t("{shown} of {total} papers", { shown: shown.length, total: papers.length }) : ""}
        </span>
      </div>

      {picked.length > 0 && (
        <div className="relative mt-2 flex flex-wrap items-center gap-2 rounded-lg border border-accent/40 bg-accent-soft px-3 py-2 text-xs" onClick={(e) => e.stopPropagation()}>
          <span className="font-medium text-accent">{t("{n} selected", { n: picked.length })}</span>
          <button type="button" onClick={() => setSelected(new Set())} className="text-soft hover:text-ink">
            {t("Clear")}
          </button>
          <span className="mx-1 h-4 w-px bg-line" aria-hidden="true" />
          <select aria-label={t("Set the reading status")} disabled={busy} className={`${inputCls} !w-auto !py-1 text-xs`} value="" onChange={(e) => e.target.value && setStatusOfSelected(e.target.value as PaperStatus)}>
            <option value="">{t("Set status…")}</option>
            {(Object.keys(STATUS_LABEL) as PaperStatus[]).map((s) => (
              <option key={s} value={s}>
                {t(STATUS_LABEL[s])}
              </option>
            ))}
          </select>
          <select aria-label={t("Set the rating")} disabled={busy} className={`${inputCls} !w-auto !py-1 text-xs`} value="" onChange={(e) => e.target.value !== "" && rateSelected(Number(e.target.value))}>
            <option value="">{t("Rate…")}</option>
            {[5, 4, 3, 2, 1, 0].map((n) => (
              <option key={n} value={n}>
                {n ? "★".repeat(n) : t("No rating")}
              </option>
            ))}
          </select>
          <form
            className="flex items-center gap-1"
            onSubmit={(e) => {
              e.preventDefault();
              addTagToSelected();
            }}
          >
            <input value={tagText} onChange={(e) => setTagText(e.target.value)} placeholder={t("Add tags")} aria-label={t("Add tags")} className={`${inputCls} !w-28 !py-1 text-xs`} />
            <button type="submit" disabled={busy || !tagText.trim()} className="rounded-md border border-line px-2 py-1 hover:border-accent disabled:opacity-40">
              {t("Add")}
            </button>
          </form>
          <div className="relative">
            {menuBtn("collect", t("Collection"), !collections.some((c) => !c.smart) || busy)}
            {menu === "collect" && (
              <div className={popup}>
                {collections.filter((c) => !c.smart).map((c) => (
                  <button key={c.id} type="button" onClick={() => addToCollection(c)} className="block w-full px-3 py-1.5 text-left hover:bg-card">
                    {c.name} <span className="text-xs text-soft">{c.count}</span>
                  </button>
                ))}
              </div>
            )}
          </div>
          {collectionId && !collections.find((c) => c.id === collectionId)?.smart && (
            <button type="button" disabled={busy} onClick={removeFromCollection} className="rounded-md border border-line px-2.5 py-1 hover:border-accent disabled:opacity-40">
              {t("Take out of this collection")}
            </button>
          )}
          <div className="relative">
            {menuBtn("cite", t("Copy citations"))}
            {menu === "cite" && (
              <div className={`${popup} w-72`}>
                {common.map((s) => (
                  <button key={s.id} type="button" onClick={() => copyCitations(s.id)} className={`block w-full px-3 py-1.5 text-left hover:bg-card ${citeStyle === s.id ? "font-medium text-accent" : ""}`}>
                    {shortTitle(s)}
                  </button>
                ))}
                {engine && (
                  <div className="border-t border-line p-2">
                    <StyleSearch value={citeStyle} onChanged={reloadStyles} onPick={copyCitations} />
                  </div>
                )}
              </div>
            )}
          </div>
          <div className="relative">
            {menuBtn("export", t("Export"))}
            {menu === "export" && (
              <div className={popup}>
                {EXPORTS.map((f) => (
                  <a key={f.id} href={paperExportUrl(f.id, "", null, pickedIds)} onClick={() => setMenu("")} className="block px-3 py-1.5 hover:bg-card">
                    {f.label}
                  </a>
                ))}
                <a href={paperExportUrl(listFormat, "", null, pickedIds)} onClick={() => setMenu("")} className="block border-t border-line px-3 py-1.5 hover:bg-card">
                  {t("Reference list ({style})", { style: styleName })}
                </a>
              </div>
            )}
          </div>
          <button type="button" disabled={busy} onClick={() => findFullText(pickedIds)} className="rounded-md border border-line px-2.5 py-1 hover:border-accent disabled:opacity-40">
            {t("Find full text")}
          </button>
          <button type="button" disabled={busy} onClick={() => fillSome(pickedIds)} className="rounded-md border border-line px-2.5 py-1 hover:border-accent disabled:opacity-40">
            {t("Fill in details")}
          </button>
          <button type="button" disabled={busy} onClick={() => checkSome(pickedIds)} className="rounded-md border border-line px-2.5 py-1 hover:border-accent disabled:opacity-40">
            {t("Check retractions")}
          </button>
          <button type="button" disabled={busy} onClick={() => pushSome(pickedIds)} className="rounded-md border border-line px-2.5 py-1 hover:border-accent disabled:opacity-40">
            {t("Push to Zotero")}
          </button>
          <button type="button" disabled={busy} onClick={trashSelected} className="ml-auto rounded-md border border-warn/60 px-2.5 py-1 text-warn disabled:opacity-40">
            {t("Remove")}
          </button>
        </div>
      )}
      <div className="mt-2 text-sm">
        <button type="button" onClick={() => setLinksOpen((v) => !v)} aria-expanded={linksOpen} className="text-accent hover:underline">
          ＋ {t("Paste full-text links")}
        </button>
        {linksOpen && (
          <div className="mt-2 space-y-2 rounded-xl border border-line bg-card p-3">
            <p className="text-xs text-soft">
              {t("One address per line: a PDF, or an article's web page (the PDF it points to is downloaded). Each is attached to its paper by the DOI in the PDF; a paper the library does not have is added. A page that needs a login cannot be downloaded: save the PDF yourself and drop it here.")}
            </p>
            <textarea
              value={linksText}
              onChange={(e) => setLinksText(e.target.value)}
              rows={4}
              placeholder="https://…/article.pdf"
              aria-label={t("Full-text links")}
              className="w-full rounded-md border border-line bg-paper px-2.5 py-1.5 font-mono text-xs outline-none focus:border-accent"
            />
            <div className="flex items-center gap-2">
              <button type="button" disabled={linksBusy || !/https?:\/\//.test(linksText)} onClick={sendLinks} className="rounded-md bg-accent px-3 py-1.5 text-sm text-white disabled:opacity-40 dark:text-black">
                {linksBusy ? t("Downloading…") : t("Download and attach")}
              </button>
            </div>
            {linkResults.length > 0 && (
              <ul className="space-y-1 text-xs">
                {linkResults.map((r) => (
                  <li key={r.url} className={r.status === "error" || r.status === "unmatched" ? "text-warn" : "text-ink-2"}>
                    <span aria-hidden="true">{r.status === "error" || r.status === "unmatched" ? "✗" : "✓"}</span>{" "}
                    <span className="break-all">{r.paper?.title || r.url}</span>
                    {" — "}
                    {r.status === "attached" ? t("attached") : r.status === "created" ? t("paper added") : r.status === "has_pdf" ? t("the paper already had a PDF") : r.status === "unmatched" ? t("downloaded, but it matched no paper and carries no DOI") : r.error}
                  </li>
                ))}
              </ul>
            )}
          </div>
        )}
      </div>
      {ftBatch && (ftBatch.running || ftBatch.missing > 0) && (
        <p role="status" className="mt-2 flex flex-wrap items-center gap-2 text-sm text-soft">
          {ftBatch.running ? (
            <>
              <span className="inline-block size-3 animate-spin rounded-full border-2 border-line border-t-accent" aria-hidden="true" />
              {t("Looking for full text: {i} of {n}…", { i: Math.min(ftBatch.done + 1, ftBatch.total), n: ftBatch.total })}
              {ftBatch.found > 0 && <span className="text-accent">{t("{n} found", { n: ftBatch.found })}</span>}
            </>
          ) : (
            <>
              {t("{n} papers have no full text yet.", { n: ftBatch.missing })}
              <button type="button" onClick={startBatch} className="rounded-md border border-line px-2.5 py-0.5 text-accent hover:border-accent">
                {t("Find full text for all of them")}
              </button>
              {ftBatch.done > 0 && <span>{t("Last run: {found} found, {failed} not open access", { found: ftBatch.found, failed: ftBatch.failed })}</span>}
            </>
          )}
        </p>
      )}
      {msg && (
        <p role="status" className={`mt-2 text-sm ${msg.ok ? "text-accent" : "text-warn"}`}>
          {msg.text}
        </p>
      )}

      <div className="mt-3 flex min-h-0 flex-1 flex-col overflow-hidden rounded-xl border border-line bg-card lg:flex-row">
        <div className="flex min-h-[16rem] min-w-0 flex-1 flex-col" role="grid" aria-label={t("Papers")} aria-rowcount={shown.length}>
          <div role="row" className={`${GRID} items-center border-b border-line bg-panel`}>
            <label className="grid place-items-center">
              <input type="checkbox" aria-label={t("Select all")} checked={order.length > 0 && picked.length === order.length} onChange={toggleAll} />
            </label>
            {head("rating", "Rating", "hidden xl:flex")}
            {head("title", "Title")}
            {head("authors", "Authors", "hidden lg:flex")}
            {head("year", "Year")}
            {head("journal", "Journal", "hidden xl:flex")}
            {head("status", "Status")}
          </div>
          <div ref={tableRef} tabIndex={0} onKeyDown={onKey} aria-label={t("Papers")} className="min-h-0 flex-1 overflow-y-auto outline-none focus-visible:ring-1 focus-visible:ring-accent">
            {papers === null && <p className="p-6 text-sm text-soft">{t("Loading…")}</p>}
            {papers && shown.length === 0 && (
              <p className="p-10 text-center text-sm text-soft">
                {q || status || !noFiltersShown ? t("No paper matches.") : collectionId ? t("This collection is empty. Select papers in the library and add them here.") : t("No papers yet. Add some above, or ask the agent to save a paper for you.")}
              </p>
            )}
            {shown.map((p) => {
              const on = selected.has(p.id);
              const open = activeId === p.id;
              return (
                <div
                  key={p.id}
                  data-id={p.id}
                  role="row"
                  aria-selected={on}
                  onClick={(e) => click(e, p.id)}
                  className={`${GRID} cursor-pointer items-start border-b border-line/60 text-sm ${open ? "bg-accent-soft" : on ? "bg-codebg" : "hover:bg-panel"}`}
                >
                  <label className="grid place-items-center pt-2.5" onClick={(e) => e.stopPropagation()}>
                    <input type="checkbox" aria-label={t("Select this paper")} checked={on} onChange={() => toggle(p.id)} />
                  </label>
                  <div className="hidden px-2 pt-2.5 xl:block">
                    <Stars value={p.rating} size="text-xs" />
                  </div>
                  <div className="min-w-0 px-2 py-2">
                    <p className="line-clamp-2 font-medium leading-snug">
                      {p.retraction && (
                        <span className={`mr-1.5 rounded px-1 py-px text-[11px] font-normal ${p.retraction.state === "retracted" ? "bg-warn/15 text-warn" : "bg-amber-500/15 text-amber-600 dark:text-amber-400"}`}>
                          {p.retraction.state === "retracted" ? t("Retracted") : p.retraction.state === "concern" ? t("Concern") : t("Corrected")}
                        </span>
                      )}
                      {p.doc_type !== "article-journal" && <span className="mr-1.5 rounded bg-codebg px-1 py-px text-[11px] font-normal text-soft">{t(DOC_TYPES.find((d) => d.id === p.doc_type)?.label ?? p.doc_type)}</span>}
                      {p.title || p.url}
                    </p>
                    <p className="mt-0.5 truncate text-xs text-soft lg:hidden">{[authorLine(p.authors), p.journal].filter(Boolean).join(" · ")}</p>
                    <p className="mt-1 empty:hidden">
                      <FileUseBadge id={`paper:${p.id}`} />
                    </p>
                    {p.tags.length > 0 && (
                      <p className="mt-1 flex flex-wrap gap-1">
                        {p.tags.slice(0, 3).map((tag) => (
                          <span key={tag} className="rounded-full bg-codebg px-1.5 py-px text-[11px] text-soft">
                            {tag}
                          </span>
                        ))}
                      </p>
                    )}
                  </div>
                  <p className="hidden truncate px-2 pt-2.5 text-xs text-soft lg:block" title={p.authors}>
                    {authorLine(p.authors)}
                  </p>
                  <p className="px-2 pt-2.5 text-xs tabular-nums text-soft">{p.year}</p>
                  <p className="hidden truncate px-2 pt-2.5 text-xs text-soft xl:block" title={p.journal}>
                    {p.journal}
                  </p>
                  <p className="flex items-center gap-1.5 px-2 pt-2.5 text-xs text-soft">
                    <span className={`size-2 shrink-0 rounded-full ${STATUS_DOT[p.status]}`} title={t(STATUS_LABEL[p.status])} />
                    <span className="sr-only">{t(STATUS_LABEL[p.status])}</span>
                    {p.has_pdf ? <span title={t("PDF saved")}>PDF</span> : p.has_text ? <span title={t("Article text saved")}>{t("Text")}</span> : null}
                  </p>
                </div>
              );
            })}
          </div>
        </div>
        {active ? (
          <PaperDetail
            key={active.id}
            paper={active}
            inScope={scope !== null}
            busy={busy}
            onClose={() => setActiveId(null)}
            onChange={change}
            onRemove={removeOne}
            onFetchPdf={fetchOne}
            onUploadPdf={uploadOne}
            onPushZotero={pushOne}
            onCheckRetraction={(id) => checkSome([id])}
            onFillDetails={(id) => fillSome([id])}
            onVerifyAuthors={verifyOne}
            onUnlinkHere={(id) => scope && unlinkPaper(id, scope.level, scope.ref_id).then(() => load()).catch(failed)}
            onLinkHere={(id) => scope && linkPaper(id, scope.level, scope.ref_id).then(() => load()).catch(failed)}
            onChanged={load}
            onNotice={(ok, text) => setMsg({ ok, text })}
          />
        ) : (
          <aside className="hidden place-items-center border-l border-line bg-panel p-6 text-center text-sm text-soft lg:grid lg:w-[26rem] lg:shrink-0">
            <p>{t("Choose a paper to see its details, abstract, notes and citations. Ctrl or Shift selects several for tags, collections, export and copying citations.")}</p>
          </aside>
        )}
      </div>
    </div>
  );
}
