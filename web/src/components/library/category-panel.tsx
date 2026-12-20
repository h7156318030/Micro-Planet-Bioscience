"use client";

import { useRouter } from "next/navigation";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  addLibrary,
  deleteLibraryCategory,
  deleteLibraryFile,
  getLibraries,
  getLibraryFiles,
  getModels,
  getProjectLinks,
  setProjectLink,
  libraryFileText,
  libraryFileUrl,
  moveLibrary,
  removeLibrary,
  renameLibrary,
  reindexLibrary,
  renameLibraryCategory,
  searchLibraries,
  setLibraryFileMeta,
  setModelRoles,
  type FileLibrary,
  type LibraryCategory,
  type LibraryFile,
  type LibrarySearchHit,
} from "@/lib/api";
import { formatSize } from "@/components/results/results-panel";
import { KbList } from "@/components/library/kb-list";
import { NotionCard } from "@/components/library/notion-card";
import { Toggle, btnPrimary, btnSmall, inputCls } from "@/components/settings/ui";
import { FILE_CLASSES, classOf, type FileClass } from "@/lib/file-kinds";
import { baseName, dirName, groupByFolder, markWords, previewKind, queryWords, sortMaterial, type FileSort } from "@/lib/library-files";
import { setPrefill } from "@/lib/prefill";
import { tr, useI18n } from "@/lib/i18n";
import { FileUseBadge } from "@/components/library/use-badge";
import { getImportTargets, setImportTarget, type ImportTarget } from "@/lib/api";
import { FolderField } from "@/components/library/folder-field";
import { DropOverlay, useLibraryDrop } from "@/components/library/use-library-drop";
import { pickFolder } from "@/lib/api";

/** What the panel shows: all its files, the starred ones, the Notion pages (other materials only), or one folder. */
type Selection = "all" | "starred" | "pages" | string;
type Row = LibraryFile & { libId: string; libName: string; libPath: string };

/** The name a category shows: the built-in ones are translated, the user's own are shown as written. */
export const categoryLabel = (c: LibraryCategory, t: (s: string) => string) => (c.builtin ? t(c.name) : c.name);

const CLASS_LABEL: Record<FileClass, string> = { document: "Documents", table: "Tables", image: "Images", code: "Code", other: "Other" };
const KIND_BADGE: Record<string, string> = { pdf: "PDF", docx: "DOC", text: "TXT", html: "HTML" };
const EXT_COLOR: Record<FileClass, string> = {
  document: "bg-rose-500/10 text-rose-600 dark:text-rose-400",
  table: "bg-emerald-500/10 text-emerald-600 dark:text-emerald-400",
  image: "bg-sky-500/10 text-sky-600 dark:text-sky-400",
  code: "bg-violet-500/10 text-violet-600 dark:text-violet-400",
  other: "bg-codebg text-soft",
};

/** A small tile with the file's extension, coloured by kind, so a list of documents reads at a glance. */
function Badge({ name }: { name: string }) {
  const ext = name.includes(".") ? name.slice(name.lastIndexOf(".") + 1).toUpperCase().slice(0, 4) : "·";
  return <span className={`grid h-8 w-9 shrink-0 place-items-center rounded-md text-[10px] font-semibold ${EXT_COLOR[classOf(name)]}`}>{ext}</span>;
}

function Marked({ text, words }: { text: string; words: string[] }) {
  return (
    <>
      {markWords(text, words).map((p, i) =>
        p.hit ? (
          <mark key={i} className="rounded bg-amber-300/60 px-px text-inherit dark:bg-amber-500/40">
            {p.text}
          </mark>
        ) : (
          <span key={i}>{p.text}</span>
        ),
      )}
    </>
  );
}

/**
 * One category of the library as a document manager: its folders on the left, the files in the middle (grouped by sub-folder, filtered by kind,
 * searched by name and by what is inside them), and the file chosen on the right (a preview, a star and a note, and the way to ask the agent about
 * it). The agent searches the same files. Other materials also keeps the Notion pages.
 */
/** `project` is the project the person works in; `scope` says which level of the library is open: "project" (level 1: the folders this project uses) or "master" (level 2: all folders). */
export function CategoryPanel({ category, categories, onChanged, project = null, scope = "master", refreshKey = 0 }: { category: LibraryCategory; categories: LibraryCategory[]; onChanged: () => void; project?: { id: string; name: string } | null; scope?: "project" | "master"; refreshKey?: number }) {
  const { t } = useI18n();
  const router = useRouter();
  const [libs, setLibs] = useState<FileLibrary[] | null>(null);
  const [sel, setSel] = useState<Selection>("all");
  const [files, setFiles] = useState<Record<string, LibraryFile[]>>({});
  const [query, setQuery] = useState("");
  const [typed, setTyped] = useState("");
  const [inside, setInside] = useState(true);
  const [hits, setHits] = useState<LibrarySearchHit[] | null>(null);
  const [cls, setCls] = useState<FileClass | "">("");
  const [sort, setSort] = useState<FileSort>("name");
  const [openFile, setOpenFile] = useState<{ libId: string; rel: string } | null>(null);
  const [closed, setClosed] = useState<Record<string, boolean>>({});
  const [access, setAccess] = useState<boolean | null>(null);
  const [adding, setAdding] = useState(false);
  const [newFolder, setNewFolder] = useState<string | null>(null); // the name being typed for a new folder (null: closed)
  const [mode, setMode] = useState<"existing" | "new">("existing"); // add a folder that exists, or make a new one
  const [folderRename, setFolderRename] = useState<{ id: string; name: string } | null>(null);
  const [path, setPath] = useState("");
  const [name, setName] = useState("");
  const [renaming, setRenaming] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const [version, setVersion] = useState(0);
  const [importDefault, setImportDefault] = useState("");
  const [linked, setLinked] = useState<string[] | null>(null); // the folders the project uses (null: not read yet, or no project)

  useEffect(() => {
    getImportTargets()
      .then((r) => setImportDefault(r.targets.find((x: ImportTarget) => x.category === category.id)?.default_path ?? ""))
      .catch(() => undefined);
  }, [category.id]);

  const isOther = category.id === "other"; // the Notion pages are kept with the other materials
  const inProject = scope === "project" && !!project;
  const folders = useMemo(() => (libs ?? []).filter((l) => l.category === category.id && (!inProject || (linked ?? []).includes(l.id))), [libs, category.id, inProject, linked]);
  const masterFolders = useMemo(() => (libs ?? []).filter((l) => l.category === category.id), [libs, category.id]);
  const active: Selection = sel === "all" || sel === "starred" || sel === "pages" || folders.some((l) => l.id === sel) ? sel : "all";
  const current = folders.find((l) => l.id === active) ?? null;
  const others = categories.filter((c) => c.id !== category.id);
  const words = useMemo(() => queryWords(query), [query]);

  useEffect(() => {
    if (!project) return;
    let alive = true;
    getProjectLinks(project.id)
      .then((r) => alive && setLinked(r.library))
      .catch(() => alive && setLinked([]));
    return () => {
      alive = false;
    };
  }, [project]);
  const link = (libId: string, on: boolean) => (project ? setProjectLink("library", libId, project.id, on).then((r) => setLinked(r.library)) : Promise.resolve());

  const failure = (e: unknown) => ({ ok: false, text: e instanceof Error ? e.message : String(e) });

  const loadFolders = useCallback(
    () =>
      getLibraries()
        .then((r) => setLibs(r.libraries))
        .catch((e) => setMsg(failure(e))),
    [],
  );

  useEffect(() => {
    loadFolders();
    getModels()
      .then((m) => setAccess(m.roles.library_access))
      .catch((e) => setMsg(failure(e)));
  }, [loadFolders, refreshKey]);

  useEffect(() => {
    const timer = setTimeout(() => setQuery(typed), 250);
    return () => clearTimeout(timer);
  }, [typed]);

  // The files of every folder of the category (read again when the folders change or something was edited).
  useEffect(() => {
    if (folders.length === 0) return;
    Promise.all(folders.map(async (l) => [l.id, (await getLibraryFiles(l.id)).files] as const))
      .then((pairs) => setFiles((prev) => ({ ...prev, ...Object.fromEntries(pairs) })))
      .catch((e) => setMsg(failure(e)));
  }, [folders, version]);

  // What is inside the files: asked of the server (it reads the index, in Chinese too), only when there is a search and the box is ticked.
  useEffect(() => {
    if (!query.trim() || !inside || active === "pages") return;
    let alive = true;
    searchLibraries(query.trim(), { category: category.id, library_id: current?.id, limit: 30 })
      .then((r) => alive && setHits(r.results))
      .catch((e) => alive && setMsg(failure(e)));
    return () => {
      alive = false;
    };
  }, [query, inside, active, category.id, current?.id, version]);
  const showHits = Boolean(query.trim()) && inside && active !== "pages" && hits !== null;

  const changed = () => {
    setVersion((v) => v + 1);
    onChanged();
  };

  const act = async (fn: () => Promise<unknown>, ok: string): Promise<boolean> => {
    setBusy(true);
    setMsg(null);
    try {
      await fn();
      setMsg({ ok: true, text: ok });
      await loadFolders();
      changed();
      return true;
    } catch (e) {
      setMsg(failure(e));
      return false;
    } finally {
      setBusy(false);
    }
  };

  // One click: the system dialog opens, and the folder chosen is added and indexed at once.
  const quickAddFolder = async () => {
    setMsg(null);
    let chosen = "";
    try {
      chosen = (await pickFolder("", t("Choose a folder"))).path;
    } catch (e) {
      setMsg(failure(e));
      return;
    }
    if (!chosen) return; // the dialog was closed
    const ok = await act(async () => {
      const lib = await addLibrary(chosen, "", category.id, false);
      if (inProject) await link(lib.id, true);
    }, t("Added and indexed."));
    if (ok) setSel("all");
  };
  // Files dragged onto this page (or chosen with Add files) go straight into the category.
  const drop = useLibraryDrop(category.id, (r) => {
    setMsg(r);
    void loadFolders();
    changed();
  });
  const fileInput = useRef<HTMLInputElement>(null);

  const deleteFolder = (l: FileLibrary) => {
    if (!window.confirm(tr("Remove the folder “{name}” from the library? It moves to Trash (recoverable) and 0 source disk files are deleted.", { name: l.name }))) return;
    act(() => removeLibrary(l.id), t("Removed from library (0 disk files deleted; recoverable from Trash).")).then(() => setSel("all"));
  };

  const setAccessTo = (v: boolean) =>
    setModelRoles({ library_access: v })
      .then((m) => {
        setAccess(m.roles.library_access);
        setMsg({ ok: true, text: t("Saved. Applies from the next task.") });
      })
      .catch((e) => setMsg(failure(e)));

  const allRows: Row[] = useMemo(
    () => folders.flatMap((l) => (files[l.id] ?? []).map((f) => ({ ...f, libId: l.id, libName: l.name, libPath: l.path }))),
    [folders, files],
  );
  const starredCount = allRows.filter((r) => r.starred).length;
  const inScope = useMemo(() => allRows.filter((r) => (active === "all" || active === "starred" ? true : r.libId === active) && (active !== "starred" || r.starred)), [allRows, active]);
  const classCounts = useMemo(() => {
    const out: Record<FileClass, number> = { image: 0, table: 0, document: 0, code: 0, other: 0 };
    for (const r of inScope) out[classOf(r.rel)] += 1;
    return out;
  }, [inScope]);
  const rows = useMemo(() => {
    const q = query.trim().toLowerCase();
    const matched = inScope.filter((r) => (!cls || classOf(r.rel) === cls) && (!q || inside || words.every((w) => r.rel.toLowerCase().includes(w)) || r.rel.toLowerCase().includes(q)));
    return sortMaterial(matched, sort);
  }, [inScope, cls, query, inside, words, sort]);
  const groups = useMemo(() => groupByFolder(rows), [rows]);
  const totalBytes = inScope.reduce((n, r) => n + r.size, 0);

  const opened = openFile ? (allRows.find((r) => r.libId === openFile.libId && r.rel === openFile.rel) ?? null) : null;
  const openByHit = (h: LibrarySearchHit) => setOpenFile({ libId: h.library_id, rel: h.path });

  const navItem = (on: boolean) =>
    `flex w-full items-center justify-between gap-2 rounded-lg px-3 py-1.5 text-left text-sm ${on ? "bg-card font-medium text-ink shadow-sm" : "text-soft hover:bg-card hover:text-ink"}`;

  const star = (r: Row) =>
    setLibraryFileMeta(r.libId, r.rel, { starred: !r.starred })
      .then(() => setVersion((v) => v + 1))
      .catch((e) => setMsg(failure(e)));

  return (
    <div className="relative flex h-full min-h-0 w-full" {...drop.props}>
      <DropOverlay show={drop.over} label={t("Drop to add to {name}", { name: categoryLabel(category, t) })} />
      <aside className="flex w-60 shrink-0 flex-col border-r border-line bg-panel">
        <div className="border-b border-line px-4 py-4">
          <p className="text-xs tracking-wider text-soft">{inProject && project ? t("Project: {name}", { name: project.name }) : t("Master library")}</p>
          {renaming !== null ? (
            <form
              className="mt-1 flex gap-1"
              onSubmit={(e) => {
                e.preventDefault();
                act(() => renameLibraryCategory(category.id, renaming), t("Renamed.")).then(() => setRenaming(null));
              }}
            >
              <input className={inputCls} value={renaming} onChange={(e) => setRenaming(e.target.value)} maxLength={40} aria-label={t("Category name")} autoFocus />
              <button type="submit" disabled={busy || !renaming.trim()} className={btnSmall}>
                {t("Save")}
              </button>
            </form>
          ) : (
            <h1 className="font-serif text-xl font-semibold leading-tight">{categoryLabel(category, t)}</h1>
          )}
          <p className="mt-1 text-xs text-soft">
            {t("{n} folders", { n: folders.length })} · {t("{n} files", { n: allRows.length })} · {formatSize(allRows.reduce((n, r) => n + r.size, 0))}
          </p>
        </div>

        <nav aria-label={t("Folders")} className="flex-1 space-y-0.5 overflow-y-auto px-2 py-3">
          <button type="button" className={navItem(active === "all")} onClick={() => setSel("all")}>
            <span>{t("All files")}</span>
            <span className="text-xs text-soft">{allRows.length}</span>
          </button>
          <button type="button" className={navItem(active === "starred")} onClick={() => setSel("starred")}>
            <span>★ {t("Starred")}</span>
            <span className="text-xs text-soft">{starredCount || ""}</span>
          </button>
          {folders.length > 0 && <p className="px-3 pb-1 pt-3 text-xs tracking-wider text-soft">{t("Folders")}</p>}
          {folders.map((l) =>
            folderRename?.id === l.id ? (
              <form
                key={l.id}
                className="flex gap-1 px-1 py-1"
                onSubmit={(e) => {
                  e.preventDefault();
                  act(() => renameLibrary(l.id, folderRename.name), t("Renamed.")).then(() => setFolderRename(null));
                }}
              >
                <input className={inputCls} value={folderRename.name} onChange={(e) => setFolderRename({ id: l.id, name: e.target.value })} maxLength={80} aria-label={t("Folder name")} autoFocus />
                <button type="submit" disabled={busy || !folderRename.name.trim()} className={btnSmall}>
                  {t("Save")}
                </button>
                <button type="button" onClick={() => setFolderRename(null)} className={btnSmall}>
                  {t("Cancel")}
                </button>
              </form>
            ) : (
              <div
                key={l.id}
                draggable
                onDragStart={(e) => {
                  e.dataTransfer.setData("text/x-library-folder", l.id);
                  e.dataTransfer.effectAllowed = "move";
                }}
                className="group relative cursor-grab active:cursor-grabbing"
              >
                <button type="button" className={navItem(active === l.id)} onClick={() => setSel(l.id)} title={`${l.path} — ${t("Drag to a category to move")}`}>
                  <span className="truncate">{l.name}</span>
                  <span className="shrink-0 text-xs text-soft group-hover:invisible group-focus-within:invisible">{l.files}</span>
                </button>
                <span className="absolute right-1.5 top-1/2 hidden -translate-y-1/2 gap-0.5 group-focus-within:flex group-hover:flex">
                  <button type="button" onClick={() => setFolderRename({ id: l.id, name: l.name })} title={t("Rename the folder")} aria-label={t("Rename the folder")} className="grid size-6 place-items-center rounded text-soft hover:bg-panel hover:text-ink">
                    ✎
                  </button>
                  <button type="button" onClick={() => deleteFolder(l)} title={t("Remove from library (source disk files are never deleted)")} aria-label={t("Remove from library (source disk files are never deleted)")} className="grid size-6 place-items-center rounded text-soft hover:bg-panel hover:text-warn">
                    ✕
                  </button>
                </span>
              </div>
            ),
          )}
          {isOther && (
            <button type="button" className={`${navItem(active === "pages")} mt-3`} onClick={() => setSel("pages")}>
              {t("Notion pages")}
            </button>
          )}
        </nav>

        <div className="space-y-1 border-t border-line px-3 py-2 text-xs text-soft">
          <p className="font-medium text-ink-2">{t("Import folder")}</p>
          <p>{t("Files you or the agent import into this category are saved here.")}</p>
          {folders.length === 0 ? (
            <p className="break-all">
              {t("No folder yet. One is made when the first file is imported:")} <code className="rounded bg-codebg px-1">{importDefault || "…"}</code>
            </p>
          ) : (
            <select
              aria-label={t("Import folder")}
              value={folders.find((f) => f.import_target)?.id ?? folders[0].id}
              onChange={(e) => setImportTarget(e.target.value).then(() => setVersion((v) => v + 1))}
              className="w-full rounded-md border border-line bg-paper px-2 py-1 text-xs text-ink"
            >
              {folders.map((f) => (
                <option key={f.id} value={f.id}>
                  {f.name} — {f.path}
                </option>
              ))}
            </select>
          )}
          <p>
            {t("Where new files are saved, and the folders of every sub-library, are set once on the library home.")}
          </p>
        </div>

        {inProject && project && (
          <div className="space-y-1 border-t border-line px-3 py-2 text-xs text-soft">
            <label htmlFor="add-from-master" className="block font-medium text-ink-2">
              {t("Add from the master library")}
            </label>
            {masterFolders.filter((l) => !(linked ?? []).includes(l.id)).length === 0 ? (
              <p>{t("Every folder of this category is already used by this project.")}</p>
            ) : (
              <select
                id="add-from-master"
                value=""
                onChange={(e) => e.target.value && act(() => link(e.target.value, true), t("Added to the project."))}
                className="w-full rounded-md border border-line bg-paper px-2 py-1 text-xs text-ink"
              >
                <option value="">{t("Choose a folder…")}</option>
                {masterFolders
                  .filter((l) => !(linked ?? []).includes(l.id))
                  .map((l) => (
                    <option key={l.id} value={l.id}>
                      {l.name}
                    </option>
                  ))}
              </select>
            )}
          </div>
        )}

        <div className="space-y-2 border-t border-line p-3">
          <button type="button" onClick={quickAddFolder} disabled={busy} className={`${btnPrimary} w-full`} title={t("Choose a folder: it is added and indexed at once")}>
            ＋ {t("Add folder")}
          </button>
          <div className="flex gap-2">
            <button type="button" onClick={() => fileInput.current?.click()} disabled={drop.busy} className={`${btnSmall} flex-1`} title={t("Choose files, or drag files and folders onto this page")}>
              {drop.busy ? t("Adding…") : t("＋ Add files")}
            </button>
            <button type="button" onClick={() => setNewFolder((v) => (v === null ? "" : null))} className={`${btnSmall} flex-1`} aria-expanded={newFolder !== null} title={t("Make a new empty folder for this category")}>
              {t("New folder")}
            </button>
          </div>
          {newFolder !== null && (
            // only a name: the folder is made in this category's place under the main library folder (no path to type)
            <form
              onSubmit={(e) => {
                e.preventDefault();
                const wanted = newFolder.trim();
                if (!wanted) return;
                void act(async () => {
                  const lib = await addLibrary(wanted, wanted, category.id, true);
                  if (inProject) await link(lib.id, true);
                }, t("The folder was made and added.")).then((ok) => {
                  if (!ok) return;
                  setNewFolder(null);
                  setSel("all");
                });
              }}
            >
              <input
                value={newFolder}
                onChange={(e) => setNewFolder(e.target.value)}
                onKeyDown={(e) => e.key === "Escape" && setNewFolder(null)}
                autoFocus
                maxLength={80}
                placeholder={t("Folder name, then Enter")}
                aria-label={t("Name of the new folder")}
                className="w-full rounded-md border border-line bg-paper px-2.5 py-1.5 text-sm outline-none focus:border-accent"
              />
            </form>
          )}
          <input
            ref={fileInput}
            type="file"
            multiple
            className="hidden"
            onChange={(e) => {
              void drop.add([...(e.target.files ?? [])].map((file) => ({ file, subdir: "" })));
              e.target.value = "";
            }}
          />
          {access !== null && <Toggle checked={access} onChange={setAccessTo} label={t("Let the agent search and read these materials")} />}
          {renaming === null && (
            <div className="flex flex-wrap gap-2 pt-1 text-xs">
              <button type="button" onClick={() => setRenaming(categoryLabel(category, t))} className="text-soft hover:text-ink">
                {t("Rename")}
              </button>
              {!isOther && (
                <button
                  type="button"
                  disabled={busy}
                  onClick={() => {
                    if (window.confirm(tr("Delete the category “{name}”? Its folders move to Other materials; 0 source disk files are deleted.", { name: categoryLabel(category, t) })))
                      act(() => deleteLibraryCategory(category.id), t("Category deleted."));
                  }}
                  className="text-soft hover:text-warn"
                >
                  {t("Delete category")}
                </button>
              )}
            </div>
          )}
        </div>
      </aside>

      <section className="flex min-w-0 flex-1 flex-col">
        <header className="border-b border-line px-5 py-3">
          <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
            <div className="min-w-0 flex-1">
              <h2 className="truncate font-serif text-xl font-semibold">
                {active === "all" ? t("All files") : active === "starred" ? t("Starred") : active === "pages" ? t("Notion pages") : current?.name}
              </h2>
              <p className="truncate text-xs text-soft">
                {current ? (
                  <>
                    <span className="font-mono">{current.path}</span> · {t("{n} files", { n: current.files })} · {formatSize(totalBytes)}
                    {current.indexed ? ` · ${t("indexed")} ${new Date(current.indexed * 1000).toLocaleString()}` : ""}
                  </>
                ) : active === "pages" ? (
                  t("Pages you shared from Notion.")
                ) : (
                  <>
                    {t("{n} files", { n: inScope.length })} · {formatSize(totalBytes)}
                  </>
                )}
              </p>
            </div>
            {current && project && (
              <label className="flex items-center gap-1.5 text-xs text-soft">
                <input
                  type="checkbox"
                  checked={(linked ?? []).includes(current.id)}
                  disabled={busy}
                  onChange={(e) => act(() => link(current.id, e.target.checked), e.target.checked ? t("Added to the project.") : t("Taken out of the project."))}
                />
                {t("Used by project {name}", { name: project.name })}
              </label>
            )}
            {current && (
              <div className="flex flex-wrap items-center gap-2">
                <button type="button" disabled={busy} onClick={() => act(() => reindexLibrary(current.id), t("Re-indexed."))} className={btnSmall}>
                  {t("Re-index")}
                </button>
                <select
                  aria-label={t("Move to category")}
                  value=""
                  disabled={busy || others.length === 0}
                  onChange={(e) => {
                    const to = e.target.value;
                    if (to) act(() => moveLibrary(current.id, to), t("Moved.")).then(() => setSel("all"));
                  }}
                  className="rounded-md border border-line bg-paper px-2 py-1 text-xs"
                >
                  <option value="">{t("Move to…")}</option>
                  {others.map((c) => (
                    <option key={c.id} value={c.id}>
                      {categoryLabel(c, t)}
                    </option>
                  ))}
                </select>
                <button type="button" disabled={busy} onClick={() => setFolderRename({ id: current.id, name: current.name })} className={btnSmall}>
                  {t("Rename")}
                </button>
                <button type="button" disabled={busy} onClick={() => deleteFolder(current)} title={t("Remove from library (source disk files are never deleted)")} className="rounded-md px-2 py-1 text-xs text-soft hover:text-warn disabled:opacity-40">
                  {t("Remove from library")}
                </button>
              </div>
            )}
          </div>

          {active !== "pages" && folders.length > 0 && (
            <div className="mt-3 flex flex-wrap items-center gap-2">
              <div className="flex min-w-[14rem] flex-1 items-center rounded-lg border border-line bg-card focus-within:border-accent">
                <input
                  value={typed}
                  onChange={(e) => setTyped(e.target.value)}
                  placeholder={inside ? t("Search file names and what is inside the files…") : t("Filter by file name")}
                  aria-label={t("Search the materials")}
                  className="min-w-0 flex-1 bg-transparent px-3 py-1.5 text-sm outline-none"
                />
                <label className="flex shrink-0 cursor-pointer items-center gap-1 border-l border-line px-2.5 text-xs text-soft" title={t("Also search the text inside the files")}>
                  <input type="checkbox" checked={inside} onChange={(e) => setInside(e.target.checked)} />
                  {t("Inside files")}
                </label>
              </div>
              <div role="group" aria-label={t("Kind")} className="flex flex-wrap gap-1">
                <button
                  type="button"
                  aria-pressed={cls === ""}
                  onClick={() => setCls("")}
                  className={`rounded-full border px-2.5 py-0.5 text-xs ${cls === "" ? "border-accent bg-accent-soft text-accent" : "border-line text-soft hover:border-accent"}`}
                >
                  {t("All")} {inScope.length}
                </button>
                {FILE_CLASSES.filter((c) => classCounts[c] > 0).map((c) => (
                  <button
                    key={c}
                    type="button"
                    aria-pressed={cls === c}
                    onClick={() => setCls(cls === c ? "" : c)}
                    className={`rounded-full border px-2.5 py-0.5 text-xs ${cls === c ? "border-accent bg-accent-soft text-accent" : "border-line text-soft hover:border-accent"}`}
                  >
                    {t(CLASS_LABEL[c])} {classCounts[c]}
                  </button>
                ))}
              </div>
              <select aria-label={t("Sort")} value={sort} onChange={(e) => setSort(e.target.value as FileSort)} className="rounded-md border border-line bg-paper px-2 py-1 text-xs">
                <option value="name">{t("Name")}</option>
                <option value="new">{t("Newest")}</option>
                <option value="size">{t("Largest")}</option>
              </select>
            </div>
          )}
        </header>

        {adding && (
          <form
            className="space-y-2 border-b border-line bg-panel px-5 py-3"
            onSubmit={(e) => {
              e.preventDefault();
              const made = mode === "new";
              act(async () => {
                const lib = await addLibrary(path.trim(), name.trim(), category.id, made);
                if (inProject) await link(lib.id, true);
              }, made ? t("The folder was made and added.") : t("Added and indexed.")).then((ok) => {
                if (!ok) return; // the reason stays on screen, with what was typed
                setPath("");
                setName("");
                setAdding(false);
                setSel("all");
              });
            }}
          >
            <div role="tablist" aria-label={t("Add folder")} className="flex gap-1">
              {(["existing", "new"] as const).map((m) => (
                <button
                  key={m}
                  type="button"
                  role="tab"
                  aria-selected={mode === m}
                  onClick={() => setMode(m)}
                  className={`rounded-full border px-3 py-0.5 text-xs ${mode === m ? "border-accent bg-accent-soft text-accent" : "border-line text-soft hover:border-accent"}`}
                >
                  {m === "existing" ? t("A folder on this computer") : t("A new folder")}
                </button>
              ))}
            </div>
            <div className="grid gap-2 sm:grid-cols-[1fr_11rem_auto]">
              {mode === "existing" ? (
                <FolderField value={path} onChange={setPath} placeholder={t("Choose it with Browse, or type its full path, for example D:\\Papers")} ariaLabel={t("Folder path")} required autoFocus />
              ) : (
                <input className={`${inputCls} font-mono text-xs`} value={path} onChange={(e) => setPath(e.target.value)} placeholder={t("A name for the new folder, or a full path to make")} aria-label={t("Name of the new folder")} required autoFocus />
              )}
              <input className={inputCls} value={name} onChange={(e) => setName(e.target.value)} placeholder={t("Name in the app (optional)")} aria-label={t("Library name")} />
              <button type="submit" disabled={busy || !path.trim()} className={btnPrimary}>
                {mode === "new" ? t("Make the folder") : t("Add folder")}
              </button>
            </div>
            {mode === "new" && <p className="text-xs text-soft">{t("A name makes a new folder for this category under the main library folder; a full path makes that folder where you say.")}</p>}
            {msg && !msg.ok && (
              <p role="alert" className="text-sm text-warn">
                {msg.text}
              </p>
            )}
          </form>
        )}

        {msg && !(adding && !msg.ok) && (
          <p role="status" className={`px-5 pt-3 text-sm ${msg.ok ? "text-accent" : "text-warn"}`}>
            {msg.text}
          </p>
        )}

        <div className="flex min-h-0 flex-1">
          <div className="min-h-0 min-w-0 flex-1 overflow-y-auto px-5 py-4">
            {active === "pages" ? (
              <div className="space-y-6">
                <NotionCard onChanged={changed} />
                <KbList kind="page" scope={null} version={version} onChanged={changed} />
              </div>
            ) : folders.length === 0 ? (
              <div className="rounded-xl border border-dashed border-line p-8 text-center text-sm text-soft">
                <p className="font-medium text-ink">{t("No folder in this category yet.")}</p>
                <p className="mt-1">{t("Add a folder of documents from this computer: the agent can then search and read its files, and you can search and preview them here. Nothing leaves this computer.")}</p>
                <button type="button" onClick={quickAddFolder} className={`${btnPrimary} mt-3`}>
                  ＋ {t("Add folder")}
                </button>
                <p className="mt-2 text-xs">{t("Or drag files and folders onto this page.")}</p>
              </div>
            ) : showHits ? (
              <div>
                <p className="mb-2 text-xs text-soft" aria-live="polite">
                  {t("{n} files contain {q}", { n: hits?.length ?? 0, q: query.trim() })}
                </p>
                {hits && hits.length === 0 && <p className="rounded-xl border border-dashed border-line p-6 text-sm text-soft">{t("No file matches. Scans without text cannot be searched inside; try the file name.")}</p>}
                <ul className="space-y-2">
                  {hits?.map((h) => (
                    <li key={`${h.library_id}:${h.path}`}>
                      <button
                        type="button"
                        onClick={() => openByHit(h)}
                        className={`w-full rounded-xl border bg-card p-3 text-left hover:border-accent ${openFile?.libId === h.library_id && openFile.rel === h.path ? "border-accent" : "border-line"}`}
                      >
                        <span className="flex items-center gap-3">
                          <Badge name={h.path} />
                          <span className="min-w-0 flex-1">
                            <span className="block truncate text-sm font-medium">
                              <Marked text={baseName(h.path)} words={words} />
                            </span>
                            <span className="block truncate text-xs text-soft">
                              {h.library}
                              {dirName(h.path) ? ` / ${dirName(h.path)}` : ""} · {formatSize(h.size)}
                            </span>
                          </span>
                        </span>
                        {h.snippet && (
                          <span className="mt-2 block line-clamp-3 text-xs leading-relaxed text-ink-2">
                            …<Marked text={h.snippet} words={words} />…
                          </span>
                        )}
                      </button>
                    </li>
                  ))}
                </ul>
              </div>
            ) : rows.length === 0 ? (
              <p className="rounded-xl border border-dashed border-line p-6 text-sm text-soft">
                {query || cls ? t("No file matches.") : active === "starred" ? t("No starred files yet. Star the ones you come back to.") : t("No files indexed in this folder yet.")}
              </p>
            ) : (
              <div className="space-y-4">
                {!openFile && <p className="text-xs text-soft">{t("Choose a file to preview it, star it or write a note. The agent reads the same files when you let it search these materials.")}</p>}
                {groups.map((g) => {
                  const key = `${active}/${g.dir}`;
                  const shut = Boolean(closed[key]);
                  return (
                    <section key={key} aria-label={g.dir || t("Top level")}>
                      {(groups.length > 1 || g.dir) && (
                        <button type="button" aria-expanded={!shut} onClick={() => setClosed((c) => ({ ...c, [key]: !shut }))} className="mb-1.5 flex w-full items-center gap-1.5 text-xs font-medium text-soft hover:text-ink">
                          <span aria-hidden="true">{shut ? "▸" : "▾"}</span>
                          <span className="truncate">{g.dir || t("Top level")}</span>
                          <span className="font-normal">{g.rows.length}</span>
                        </button>
                      )}
                      {!shut && (
                        <ul className="overflow-hidden rounded-xl border border-line bg-card">
                          {g.rows.map((r) => {
                            const on = openFile?.libId === r.libId && openFile.rel === r.rel;
                            return (
                              <li key={`${r.libId}:${r.rel}`} className={`flex items-center gap-3 border-b border-line/60 px-3 py-2 last:border-b-0 ${on ? "bg-accent-soft" : "hover:bg-panel"}`}>
                                <button type="button" onClick={() => setOpenFile({ libId: r.libId, rel: r.rel })} className="flex min-w-0 flex-1 items-center gap-3 text-left">
                                  <Badge name={r.rel} />
                                  <span className="min-w-0 flex-1">
                                    <span className="block truncate text-sm font-medium">{baseName(r.rel)}</span>
                                    <span className="block truncate text-xs text-soft">
                                      {active === "all" || active === "starred" ? `${r.libName} · ` : ""}
                                      {KIND_BADGE[r.kind] ?? ""} {formatSize(r.size)} · {new Date(r.mtime * 1000).toLocaleDateString()}
                                      {r.note ? ` · ✎ ${r.note.slice(0, 40)}` : ""}
                                    </span>
                                    <FileUseBadge id={`file:${r.libId}:${r.rel}`} />
                                  </span>
                                </button>
                                <button
                                  type="button"
                                  aria-label={r.starred ? t("Remove the star") : t("Star this file")}
                                  aria-pressed={r.starred}
                                  onClick={() => star(r)}
                                  className={`shrink-0 px-1 text-lg leading-none ${r.starred ? "text-amber-500" : "text-line hover:text-amber-400"}`}
                                >
                                  ★
                                </button>
                              </li>
                            );
                          })}
                        </ul>
                      )}
                    </section>
                  );
                })}
              </div>
            )}
          </div>

          {active !== "pages" && folders.length > 0 && (
            <MaterialPreview
              key={opened ? `${opened.libId}:${opened.rel}` : "none"}
              row={opened}
              words={words}
              onClose={() => setOpenFile(null)}
              onChanged={() => setVersion((v) => v + 1)}
              onAsk={(prompt) => {
                setPrefill(prompt);
                router.push("/");
              }}
            />
          )}
        </div>
      </section>
    </div>
  );
}

/** The right-hand pane: the file (a PDF or picture in a frame, text in a box), what can be done with it, and the user's star and note. */
function MaterialPreview({ row, words, onClose, onChanged, onAsk }: { row: Row | null; words: string[]; onClose: () => void; onChanged: () => void; onAsk: (prompt: string) => void }) {
  const { t } = useI18n();
  const [text, setText] = useState<{ text: string; truncated: boolean; readable: boolean } | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [note, setNote] = useState(row?.note ?? "");
  const [saved, setSaved] = useState(row?.note ?? "");
  const kind = row ? previewKind(row.rel) : "none";

  useEffect(() => {
    if (!row || kind !== "text") return;
    let alive = true;
    libraryFileText(row.libId, row.rel)
      .then((r) => alive && setText(r))
      .catch((e) => alive && setError(e instanceof Error ? e.message : String(e)));
    return () => {
      alive = false;
    };
  }, [row, kind]);

  if (!row) return null;
  const sep = row.libPath.includes("\\") ? "\\" : "/";
  const fullPath = `${row.libPath}${sep}${row.rel.split("/").join(sep)}`;
  const saveNote = () => {
    if (note === saved) return;
    setLibraryFileMeta(row.libId, row.rel, { note })
      .then(() => {
        setSaved(note);
        onChanged();
      })
      .catch((e) => setError(e instanceof Error ? e.message : String(e)));
  };

  return (
    <aside aria-label={t("File details")} className="hidden w-[24rem] shrink-0 flex-col border-l border-line bg-panel xl:flex">
      <header className="border-b border-line px-4 py-3">
        <div className="flex items-start gap-2">
          <Badge name={row.rel} />
          <div className="min-w-0 flex-1">
            <h3 className="break-words text-sm font-semibold leading-snug">{baseName(row.rel)}</h3>
            <p className="mt-0.5 truncate text-xs text-soft" title={fullPath}>
              {row.libName}
              {dirName(row.rel) ? ` / ${dirName(row.rel)}` : ""}
            </p>
            <p className="text-xs text-soft">
              {formatSize(row.size)} · {new Date(row.mtime * 1000).toLocaleString()}
            </p>
          </div>
          <button type="button" onClick={onClose} aria-label={t("Close the details")} className="grid size-7 shrink-0 place-items-center rounded-md text-soft hover:bg-card hover:text-ink">
            ✕
          </button>
        </div>
        <div className="mt-3 flex flex-wrap gap-2 text-xs">
          <a href={libraryFileUrl(row.libId, row.rel)} target="_blank" rel="noreferrer" className="rounded-md bg-accent px-2.5 py-1 text-white dark:text-black">
            {t("Open")}
          </a>
          <a href={libraryFileUrl(row.libId, row.rel, true)} className="rounded-md border border-line px-2.5 py-1 hover:border-accent">
            {t("Download")}
          </a>
          <button type="button" onClick={() => navigator.clipboard?.writeText(fullPath).catch(() => {})} className="rounded-md border border-line px-2.5 py-1 hover:border-accent">
            {t("Copy path")}
          </button>
          <button
            type="button"
            onClick={() => onAsk(tr("Read the file “{file}” in my materials (folder {folder}) and answer from it: ", { file: row.rel, folder: row.libName }))}
            className="rounded-md border border-line px-2.5 py-1 hover:border-accent"
          >
            {t("Ask the agent about it")}
          </button>
          <button
            type="button"
            onClick={() => {
              if (!window.confirm(tr("Delete the file “{file}”? It goes to the trash and can be brought back.", { file: baseName(row.rel) }))) return;
              deleteLibraryFile(row.libId, row.rel)
                .then(() => {
                  onChanged();
                  onClose();
                })
                .catch((e) => setError(e instanceof Error ? e.message : String(e)));
            }}
            className="rounded-md border border-line px-2.5 py-1 text-soft hover:border-warn hover:text-warn"
          >
            {t("Delete")}
          </button>
        </div>
      </header>

      <div className="min-h-0 flex-1 overflow-y-auto">
        {kind === "pdf" && <iframe title={baseName(row.rel)} src={libraryFileUrl(row.libId, row.rel)} className="h-[28rem] w-full border-b border-line bg-white" />}
        {kind === "image" && (
          // eslint-disable-next-line @next/next/no-img-element
          <img src={libraryFileUrl(row.libId, row.rel)} alt={baseName(row.rel)} className="max-h-[28rem] w-full border-b border-line object-contain" />
        )}
        {kind === "text" && (
          <div className="border-b border-line p-3">
            {text === null && !error && <p className="text-xs text-soft">{t("Loading…")}</p>}
            {text && !text.readable && <p className="text-xs text-soft">{t("No readable text in this file.")}</p>}
            {text && text.readable && (
              <pre className="max-h-[28rem] overflow-auto whitespace-pre-wrap break-words rounded-lg bg-codebg p-3 text-xs leading-relaxed">
                <Marked text={text.text} words={words} />
                {text.truncated ? `\n… ${t("(the start of the file)")}` : ""}
              </pre>
            )}
          </div>
        )}
        {kind === "none" && <p className="border-b border-line p-4 text-xs text-soft">{t("This kind of file has no preview here. Open it to use your computer's own program.")}</p>}
        {error && <p className="px-4 pt-2 text-xs text-warn">{error}</p>}
        <div className="space-y-2 p-4">
          <label className="block text-xs text-soft">
            {t("Your note on this file")}
            <textarea className={`${inputCls} mt-1 min-h-[5rem] text-ink`} rows={4} value={note} onChange={(e) => setNote(e.target.value)} onBlur={saveNote} placeholder={t("What it is for, which section matters…")} />
          </label>
          <p className="text-xs text-soft">{t("The note is saved when you leave the box. It stays when the folder is indexed again.")}</p>
        </div>
      </div>
    </aside>
  );
}
