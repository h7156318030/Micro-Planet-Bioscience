"use client";

import { useCallback, useEffect, useState } from "react";
import {
  addLibraryCategory,
  deleteLibraryCategory,
  setLibraryCategoryTop,
  getLibraryCategories,
  moveLibrary,
  renameLibraryCategory,
  reorderLibraryCategories,
  kbRebuild,
  listCollections,
  listPapers,
  listProjects,
  listLibraryTrash,
  paperDuplicates,
  type Collection,
  type LibraryCategory,
  type Project,
} from "@/lib/api";
import { useI18n } from "@/lib/i18n";
import { Icon } from "@/components/ui/icon";
import { PaperLibrary, type Level } from "@/components/library/paper-library";
import { CategoryPanel, categoryLabel } from "@/components/library/category-panel";
import { DuplicatesView, InboxView, JournalsView } from "@/components/library/library-views";
import { CollectionsView } from "@/components/library/collections-view";
import { CitationStyles } from "@/components/library/citation-styles";
import { TemplatesView } from "@/components/library/templates-view";
import { TrashView } from "@/components/library/trash-view";
import { SitesPanel } from "@/components/library/sites-panel";
import { LibraryHome } from "@/components/library/library-home";
import { LiteratureExtractor } from "@/components/library/literature-extractor";

const PROJECT_KEY = "project"; // the workspace keeps the project the person is working in here

/** The views of the paper library (the built-in category). */
type Section =
  | { kind: "papers"; level: Level; refId: string; collectionId?: string }
  | { kind: "inbox" }
  | { kind: "duplicates" }
  | { kind: "journals" }
  | { kind: "collections" }
  | { kind: "citations" }
  | { kind: "templates" }
  | { kind: "sites" }
  | { kind: "extractor" }
  | { kind: "home" }
  | { kind: "trash" };

const ALL_PAPERS: Section = { kind: "papers", level: "all", refId: "" };
const HOME: Section = { kind: "home" };

type Counts = { inbox: number; papers: number; duplicates: number; trash: number };

/** The views that belong to the literature: they are tabs of one entry in the left column, not entries of their own. */
const LITERATURE: Section["kind"][] = ["papers", "inbox", "duplicates", "journals", "citations"];

/**
 * The library has two levels. Level 1 is the current project's materials (its papers, and the folders and websites it uses, by category); level 2 is each master library (everything,
 * by category). The column shows level 1 first, then level 2. A folder or a website is linked to a project from its own page, or added to the project from the master library.
 * The library: a column of its own with the library home, the literature, the folders the user keeps (regulations, templates, other materials), the websites, the collections,
 * the research templates and the trash. The literature is ONE entry; its page has the tabs: the current project's papers (when a project is open), all papers, the inbox, duplicates,
 * journals and citation styles. The page beside the column shows one view at a time; the agent searches all of it the same way.
 */
export default function LibraryPage() {
  const { t } = useI18n();
  // null: the paper library; otherwise the id of a folder category.
  const [catId, setCatId] = useState<string | null>(null);
  const [section, setSection] = useState<Section>(HOME);
  const [categories, setCategories] = useState<LibraryCategory[]>([]);
  const [projects, setProjects] = useState<Project[]>([]);
  const [currentProject, setCurrentProject] = useState<string>(""); // the project the person is working in ("" for none: quick tasks)
  const [collections, setCollections] = useState<Collection[]>([]);
  const [counts, setCounts] = useState<Counts | null>(null);
  const [rebuilding, setRebuilding] = useState(false);
  const [note, setNote] = useState<string | null>(null);
  const [newName, setNewName] = useState<string | null>(null);
  // the categories can be dragged into another order, renamed and deleted from their row
  const [dragId, setDragId] = useState<string | null>(null);
  const [dropCatId, setDropCatId] = useState<string | null>(null);
  const [panelRefresh, setPanelRefresh] = useState(0);
  const [renamingId, setRenamingId] = useState<{ id: string; name: string } | null>(null);
  const reorder = (from: string, before: string) => {
    if (from === before) return;
    const ids = categories.map((c) => c.id).filter((i) => i !== from);
    ids.splice(ids.indexOf(before), 0, from);
    setCategories(ids.map((i) => categories.find((c) => c.id === i)!)); // shown at once, then the server's answer
    reorderLibraryCategories(ids)
      .then((r) => setCategories(r.categories))
      .catch((err) => {
        setNote(err instanceof Error ? err.message : String(err));
        reloadCategories();
      });
  };
  const [folded, setFolded] = useState<Record<string, boolean>>({});
  const [scope, setScope] = useState<"project" | "master">("master"); // which level is open (the project level opens only from a project's own link)

  const reloadCategories = () =>
    getLibraryCategories()
      .then((r) => setCategories(r.categories))
      .catch((e) => setNote(e instanceof Error ? e.message : String(e)));

  // The numbers beside the views. Each one that cannot be read is left out, not shown as zero.
  const loadCounts = useCallback(() => {
    Promise.allSettled([listPapers(), paperDuplicates(), listLibraryTrash(), listCollections()]).then(([papers, dups, trash, cols]) => {
      setCounts({
        papers: papers.status === "fulfilled" ? papers.value.counts.all : -1,
        inbox: papers.status === "fulfilled" ? papers.value.counts.to_read : -1,
        duplicates: dups.status === "fulfilled" ? dups.value.groups.length : -1,
        trash: trash.status === "fulfilled" ? trash.value.items.length : -1,
      });
      if (cols.status === "fulfilled") setCollections(cols.value.collections);
    });
  }, []);

  // ?project=<id> opens that project's papers (the link from a project's nav in the workspace); ?tab=files or pages (the old
  // addresses of the knowledge folders and Notion pages) opens the other materials.
  useEffect(() => {
    const timer = setTimeout(() => {
      const params = new URLSearchParams(window.location.search);
      const project = params.get("project");
      let current = project ?? "";
      if (!current) {
        try {
          current = localStorage.getItem(PROJECT_KEY) ?? "";
        } catch {
          current = "";
        }
      }
      if (current === "quick" || current === "all") current = "";
      setCurrentProject(current);
      if (project) {
        setCatId(null);
        setScope("project");
        setSection({ kind: "papers", level: "project", refId: project });
        return;
      }
      const s = params.get("tab");
      if (s === "files" || s === "pages") setCatId("other");
      else if (s === "papers") {
        setCatId(null);
        setSection(ALL_PAPERS);
      }
    }, 0);
    return () => clearTimeout(timer);
  }, []);

  useEffect(() => {
    listProjects().then(setProjects).catch(() => {});
    reloadCategories();
  }, []);

  // The counts are read again whenever another view is opened (what was done in the last one may have changed them).
  useEffect(() => {
    const timer = setTimeout(loadCounts, 0);
    return () => clearTimeout(timer);
  }, [loadCounts, section.kind, catId]);

  const rebuild = () => {
    setRebuilding(true);
    kbRebuild()
      .then((r) => {
        setNote(t("Index rebuilt: {p} papers, {f} files, {g} Notion pages.", { p: r.papers, f: r.files, g: r.pages }));
      })
      .catch((e) => setNote(e instanceof Error ? e.message : String(e)))
      .finally(() => setRebuilding(false));
  };

  const category = categories.find((c) => c.id === catId) ?? null;
  const papersIsOpen = catId === null;
  const open = (s: Section, level: "project" | "master" = s.kind === "papers" && s.level === "project" ? "project" : "master") => {
    setCatId(null);
    setScope(level);
    setSection(s);
  };
  const openCategory = (id: string, level: "project" | "master") => {
    setScope(level);
    setCatId(id);
  };
  const row = (active: boolean) =>
    `flex w-full items-center justify-between gap-2 rounded-lg px-3 py-2 text-left text-sm ${active ? "bg-card font-medium text-ink shadow-sm" : "text-soft hover:bg-card hover:text-ink"}`;
  const number = (n: number | undefined) => (n === undefined || n < 0 ? "" : String(n));
  const master = scope === "master";
  const at = (kind: Section["kind"]) => master && papersIsOpen && section.kind === kind;
  const inLiterature = papersIsOpen && LITERATURE.includes(section.kind) && !(section.kind === "papers" && section.collectionId);
  const projectName = currentProject ? (projects.find((p) => p.id === currentProject)?.name ?? "") : "";
  // The literature opens on the current project's papers when a project is open, otherwise on all of them.
  const literatureHome: Section = currentProject && projectName ? { kind: "papers", level: "project", refId: currentProject } : ALL_PAPERS;
  const literatureTabs: { id: string; label: string; section: Section; on: boolean; count?: string }[] = [
    ...(currentProject && projectName
      ? [{ id: "project", label: t("Current project: {name}", { name: projectName }), section: { kind: "papers", level: "project", refId: currentProject } as Section, on: section.kind === "papers" && section.level === "project" }]
      : []),
    { id: "all", label: t("All papers"), section: ALL_PAPERS, on: section.kind === "papers" && section.level === "all", count: number(counts?.papers) },
    { id: "inbox", label: t("Inbox"), section: { kind: "inbox" } as Section, on: section.kind === "inbox", count: counts && counts.inbox > 0 ? String(counts.inbox) : "" },
    { id: "duplicates", label: t("Duplicates"), section: { kind: "duplicates" } as Section, on: section.kind === "duplicates", count: number(counts?.duplicates) },
    { id: "journals", label: t("Journals"), section: { kind: "journals" } as Section, on: section.kind === "journals" },
    { id: "citations", label: t("Citation styles"), section: { kind: "citations" } as Section, on: section.kind === "citations" },
  ];
  const tabBar = inLiterature ? (
    <div role="tablist" aria-label={t("Literature")} className="mb-3 flex flex-wrap items-center gap-1 border-b border-line">
      {literatureTabs.map((x) => (
        <button
          key={x.id}
          type="button"
          role="tab"
          aria-selected={x.on}
          onClick={() => open(x.section)}
          className={`-mb-px flex items-center gap-1.5 border-b-2 px-3 py-1.5 text-sm ${x.on ? "border-accent font-medium text-ink" : "border-transparent text-soft hover:text-ink"}`}
        >
          {x.label}
          {x.count ? <span className="text-xs text-soft">{x.count}</span> : null}
        </button>
      ))}
    </div>
  ) : null;
  const openCollection = papersIsOpen && section.kind === "papers" ? (section.collectionId ?? "") : "";

  const heading = (key: string, label: string, extra?: React.ReactNode) => (
    <div className="mt-5 flex items-center justify-between px-3">
      <button type="button" onClick={() => setFolded((f) => ({ ...f, [key]: !f[key] }))} aria-expanded={!folded[key]} className="flex items-center gap-1.5 text-xs tracking-wider text-soft hover:text-ink">
        <span aria-hidden="true">{folded[key] ? "▸" : "▾"}</span>
        {label}
      </button>
      {extra}
    </div>
  );

  const collectionName = openCollection ? (collections.find((c) => c.id === openCollection)?.name ?? t("Collection")) : "";
  const title = !papersIsOpen && category ? categoryLabel(category, t) : collectionName ? collectionName : inLiterature ? t("Literature") : (
    { home: t("Library home"), sites: t("Important websites"), extractor: t("Data extraction"), inbox: t("Inbox"), duplicates: t("Duplicates"), journals: t("Journals"), collections: t("Collections"), citations: t("Citation styles"), templates: t("Research templates"), trash: t("Trash"), papers: t("Literature") } as const
  )[section.kind];
  const subtitle = !papersIsOpen
    ? t("Folders on this computer, in this category. The agent can search and read their files; nothing leaves this computer.")
    : section.kind === "home"
      ? t("The main library and the sub-libraries it is made of.")
    : section.kind === "sites"
      ? t("Sites worth coming back to: regulators, databases, journals, company pages. The agent finds them with library_search, opens them with read_webpage, and the more a site is used, the higher it ranks.")
    : section.kind === "templates"
      ? t("Reusable prompt and report templates saved in your library.")
    : section.kind === "extractor"
      ? t("Extract structured data tables from papers and documents in your library.")
    : section.kind === "collections"
      ? t("Named groups of papers organized across topics and projects.")
    : section.kind === "trash"
      ? t("Removed papers and items. Restore them or empty the trash.")
    : section.kind === "inbox"
      ? t("Papers you saved and have not started yet. Read the abstract, then start reading, mark it read or ignore it.")
      : section.kind === "papers" && section.level === "project"
        ? t("The papers this project uses. All papers has everything you saved.")
        : inLiterature && section.kind !== "papers"
          ? ""
          : currentProject && projectName
            ? t("The papers you saved. Open the current project's tab to see only the papers it uses.")
            : t("All papers saved in your library.");

  // One row of a category: drag to reorder, rename, lift to the top level, delete. Used under Other materials and, for a lifted one, beside the paper library.
  const renderCategory = (c: LibraryCategory) => (
              renamingId?.id === c.id ? (
                <form
                  key={c.id}
                  className="px-1"
                  onSubmit={(e) => {
                    e.preventDefault();
                    if (!renamingId.name.trim()) return;
                    renameLibraryCategory(c.id, renamingId.name.trim())
                      .then((r) => {
                        setCategories(r.categories);
                        setRenamingId(null);
                      })
                      .catch((err) => setNote(err instanceof Error ? err.message : String(err)));
                  }}
                >
                  <input
                    value={renamingId.name}
                    onChange={(e) => setRenamingId({ id: c.id, name: e.target.value })}
                    onKeyDown={(e) => e.key === "Escape" && setRenamingId(null)}
                    onBlur={() => setRenamingId(null)}
                    maxLength={40}
                    autoFocus
                    aria-label={t("Category name")}
                    className="w-full rounded-md border border-line bg-paper px-2.5 py-1.5 text-sm outline-none focus:border-accent"
                  />
                </form>
              ) : (
                <div
                  key={c.id}
                  draggable
                  onDragStart={(e) => {
                    e.dataTransfer.setData("text/x-library-category", c.id);
                    e.dataTransfer.effectAllowed = "move";
                    setDragId(c.id);
                  }}
                  onDragEnd={() => {
                    setDragId(null);
                    setDropCatId(null);
                  }}
                  onDragOver={(e) => {
                    if (dragId && dragId !== c.id) {
                      e.preventDefault();
                    } else if (e.dataTransfer.types.includes("text/x-library-folder")) {
                      e.preventDefault();
                      e.dataTransfer.dropEffect = "move";
                      if (dropCatId !== c.id) setDropCatId(c.id);
                    }
                  }}
                  onDragLeave={() => {
                    if (dropCatId === c.id) setDropCatId(null);
                  }}
                  onDrop={(e) => {
                    e.preventDefault();
                    setDropCatId(null);
                    const libId = e.dataTransfer.getData("text/x-library-folder");
                    if (libId) {
                      moveLibrary(libId, c.id)
                        .then(() => {
                          setPanelRefresh((n) => n + 1);
                          reloadCategories();
                          setNote(t("Moved folder to {name}.", { name: categoryLabel(c, t) }));
                        })
                        .catch((err) => setNote(err instanceof Error ? err.message : String(err)));
                      return;
                    }
                    if (dragId) reorder(dragId, c.id);
                    setDragId(null);
                  }}
                  className={`group relative rounded-lg ${dragId === c.id ? "opacity-40" : ""} ${dropCatId === c.id ? "bg-accent-soft ring-2 ring-accent" : ""}`}
                  title={t("Drag to change the order, or drop a folder here to move it")}
                >
                  <button type="button" className={row(master && catId === c.id)} onClick={() => openCategory(c.id, "master")}>
                    <span className="truncate">{categoryLabel(c, t)}</span>
                    <span className="shrink-0 text-xs text-soft group-hover:invisible" title={t("{n} folders", { n: c.folders })}>{c.files ?? 0}</span>
                  </button>
                  <span className="absolute right-1.5 top-1/2 hidden -translate-y-1/2 gap-0.5 group-hover:flex group-focus-within:flex">
                    <button type="button" onClick={() => setRenamingId({ id: c.id, name: categoryLabel(c, t) })} title={t("Rename")} aria-label={t("Rename")} className="grid size-5 place-items-center rounded text-xs text-soft hover:bg-panel hover:text-ink">
                      ✎
                    </button>
                    <button
                      type="button"
                      onClick={() =>
                        setLibraryCategoryTop(c.id, !c.top)
                          .then((r) => setCategories(r.categories))
                          .catch((err) => setNote(err instanceof Error ? err.message : String(err)))
                      }
                      title={c.top ? t("Put back under Other materials") : t("Show as a folder of its own, beside the papers")}
                      aria-label={c.top ? t("Put back under Other materials") : t("Show as a folder of its own, beside the papers")}
                      className="grid size-5 place-items-center rounded text-xs text-soft hover:bg-panel hover:text-ink"
                    >
                      {c.top ? "⇩" : "⇧"}
                    </button>
                    {c.id !== "other" && (
                      <button
                        type="button"
                        title={t("Delete")}
                        aria-label={t("Delete")}
                        onClick={() => {
                          if (!window.confirm(t("Delete the category “{name}”? Its folders move to Other materials; 0 source disk files are deleted.", { name: categoryLabel(c, t) }))) return;
                          deleteLibraryCategory(c.id)
                            .then((r) => {
                              setCategories(r.categories);
                              if (catId === c.id) setCatId(null);
                              reloadCategories();
                            })
                            .catch((err) => setNote(err instanceof Error ? err.message : String(err)));
                        }}
                        className="grid size-5 place-items-center rounded text-xs text-soft hover:bg-panel hover:text-warn"
                      >
                        ✕
                      </button>
                    )}
                  </span>
                </div>
              )
  );

  return (
    <div className="flex h-full min-h-0">
      <aside className="hidden w-64 shrink-0 flex-col overflow-y-auto border-r border-line bg-panel px-3 py-4 md:flex">
        <div className="flex items-center gap-2.5 px-3">
          <span className="grid size-9 place-items-center rounded-lg bg-accent-soft text-accent">
            <Icon name="papers" size={18} />
          </span>
          <div className="min-w-0">
            <p className="truncate font-serif text-base font-semibold leading-tight">{t("Library")}</p>
            <p className="truncate text-xs text-soft">{t("Your research papers")}</p>
          </div>
        </div>

        <nav aria-label={t("Library")} className="mt-3 space-y-0.5 border-t border-line pt-3">
          <button type="button" className={row(at("home"))} onClick={() => open(HOME)}>
            <span>{t("Library home")}</span>
          </button>
          <button type="button" className={row(at("inbox"))} onClick={() => open({ kind: "inbox" })}>
            <span>{t("Inbox")}</span>
            {counts && counts.inbox > 0 ? <span className="shrink-0 rounded-full bg-accent px-1.5 text-xs text-white">{counts.inbox}</span> : null}
          </button>
          <button type="button" className={row(master && papersIsOpen && section.kind === "papers" && section.level === "all" && !section.collectionId)} onClick={() => open(ALL_PAPERS)}>
            <span>{t("All papers")}</span>
            <span className="shrink-0 text-xs text-soft">{number(counts?.papers)}</span>
          </button>
          <button type="button" className={row(at("duplicates"))} onClick={() => open({ kind: "duplicates" })}>
            <span>{t("Duplicates")}</span>
            <span className="shrink-0 text-xs text-soft">{number(counts?.duplicates)}</span>
          </button>
          <button type="button" className={row(at("trash"))} onClick={() => open({ kind: "trash" })}>
            <span>{t("Trash")}</span>
            <span className="shrink-0 text-xs text-soft">{number(counts?.trash)}</span>
          </button>
        </nav>

        {heading(
          "collections",
          t("Collections"),
          <button type="button" onClick={() => open({ kind: "collections" })} title={t("New collection")} aria-label={t("New collection")} className="grid size-5 place-items-center rounded text-soft hover:bg-card hover:text-ink">
            <Icon name="plus" size={12} />
          </button>,
        )}
        {!folded.collections && (
          <nav aria-label={t("Collections")} className="mt-1 space-y-0.5">
            {collections.length === 0 && (
              <p className="px-3 py-1 text-xs leading-relaxed text-soft">
                {t("No collections yet.")} {t("A collection groups papers by topic: fill it by hand, or let a rule fill it (a smart collection). Press + to make one.")}
              </p>
            )}
            {collections.slice(0, 12).map((c) => (
              <button key={c.id} type="button" className={row(openCollection === c.id)} onClick={() => open({ kind: "papers", level: "all", refId: "", collectionId: c.id })}>
                <span className="flex min-w-0 items-center gap-1.5">
                  {c.smart && (
                    <span title={t("Smart collection")} className="shrink-0 text-accent">
                      ⚡
                    </span>
                  )}
                  <span className="truncate">{c.name}</span>
                </span>
                <span className="shrink-0 text-xs text-soft">{c.count}</span>
              </button>
            ))}
          </nav>
        )}

        {categories.some((c) => c.top) && (
          <nav aria-label={t("Folders")} className="mt-3 space-y-0.5 border-t border-line pt-3">
            {categories.filter((c) => c.top).map(renderCategory)}
          </nav>
        )}

        {heading(
          "materials",
          t("Other materials"),
          <button type="button" onClick={() => setNewName("")} title={t("New category")} aria-label={t("New category")} className="grid size-5 place-items-center rounded text-soft hover:bg-card hover:text-ink">
            <Icon name="plus" size={12} />
          </button>,
        )}
        {!folded.materials && (
          <nav aria-label={t("Library categories")} className="mt-1 space-y-0.5">
            {categories.filter((c) => !c.top).map(renderCategory)}
            {newName !== null && (
              <form
                className="px-1 pt-1"
                onSubmit={(e) => {
                  e.preventDefault();
                  if (!newName.trim()) return;
                  addLibraryCategory(newName.trim())
                    .then((r) => {
                      setNewName(null);
                      setCategories(r.categories);
                      setCatId(r.category.id);
                    })
                    .catch((err) => setNote(err instanceof Error ? err.message : String(err)));
                }}
              >
                <input
                  value={newName}
                  onChange={(e) => setNewName(e.target.value)}
                  onBlur={() => {
                    if (!newName.trim()) setNewName(null);
                  }}
                  maxLength={40}
                  autoFocus
                  placeholder={t("Category name")}
                  aria-label={t("Category name")}
                  className="w-full rounded-md border border-line bg-paper px-2.5 py-1.5 text-sm outline-none focus:border-accent"
                />
              </form>
            )}
          </nav>
        )}

        <nav aria-label={t("More")} className="mt-auto space-y-0.5 border-t border-line pt-3">
          <button type="button" className={row(at("sites"))} onClick={() => open({ kind: "sites" })}>
            {t("Important websites")}
          </button>
          <button type="button" className={row(at("templates"))} onClick={() => open({ kind: "templates" })}>
            {t("Research templates")}
          </button>
          <button type="button" className={row(at("extractor"))} onClick={() => open({ kind: "extractor" })}>
            {t("Data extraction")}
          </button>
          <button type="button" onClick={rebuild} disabled={rebuilding} className="w-full px-3 py-1.5 text-left text-xs text-soft hover:text-ink disabled:opacity-40">
            {t("Rebuild the index")}
          </button>
          {note && <p className="px-3 pt-1 text-xs text-soft">{note}</p>}
        </nav>
      </aside>

      {!papersIsOpen && category ? (
        // A folder category is its own panel: its folders on the left, its files on the right.
        <div className="flex min-w-0 flex-1">
          <CategoryPanel key={`${category.id}:${scope}:${currentProject}`} category={category} categories={categories} onChanged={reloadCategories} project={currentProject && projectName ? { id: currentProject, name: projectName } : null} scope={scope} refreshKey={panelRefresh} />
        </div>
      ) : section.kind === "papers" ? (
        // The paper table uses the whole width and scrolls inside itself, as a reference manager does.
        <div className="flex min-h-0 min-w-0 flex-1 flex-col px-5 py-4">
          <div className="mb-3 flex items-baseline gap-3">
            <h1 className="font-serif text-2xl font-semibold">{title}</h1>
            <p className="min-w-0 truncate text-sm text-soft">{subtitle}</p>
          </div>
          {tabBar}
          <PaperLibrary key={`${section.level}:${section.refId}:${section.collectionId ?? ""}`} level={section.level} refId={section.refId} collectionId={section.collectionId} />
        </div>
      ) : (
        <div className="min-w-0 flex-1 overflow-y-auto">
          <div className="mx-auto max-w-4xl px-6 py-6">
            <div className="mb-5">
              <h1 className="font-serif text-3xl font-semibold">{title}</h1>
              {subtitle && <p className="mt-1 text-sm text-soft">{subtitle}</p>}
            </div>
            {tabBar}
            {section.kind === "inbox" && <InboxView onChanged={loadCounts} />}
            {section.kind === "duplicates" && <DuplicatesView />}
            {section.kind === "journals" && <JournalsView />}
            {section.kind === "collections" && <CollectionsView onChanged={loadCounts} />}
            {section.kind === "citations" && <CitationStyles />}
            {section.kind === "templates" && <TemplatesView />}
            {section.kind === "extractor" && <LiteratureExtractor projectId={currentProject || "quick"} />}
            {section.kind === "trash" && <TrashView onChanged={loadCounts} />}
            {section.kind === "sites" && <SitesPanel key={`${scope}:${currentProject}`} project={currentProject && projectName ? { id: currentProject, name: projectName } : null} scope={scope} />}
            {section.kind === "home" && <LibraryHome onPapers={() => open(literatureHome)} onCategory={(id) => openCategory(id, "master")} onSites={() => open({ kind: "sites" })} onTemplates={() => open({ kind: "templates" })} />}
          </div>
        </div>
      )}
    </div>
  );
}
