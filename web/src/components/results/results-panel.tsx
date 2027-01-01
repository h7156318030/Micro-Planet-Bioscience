"use client";

import { useEffect, useMemo, useState } from "react";
import { downloadUrl, downloadZip, fileUrl, type Artifact } from "@/lib/api";
import { usePreview } from "@/components/results/file-preview";
import { FileActions } from "@/components/results/file-actions";
import { currentLang, useI18n } from "@/lib/i18n";
import type { ArtifactGroup } from "@/lib/artifact-groups";
import { CardPreviewBox } from "@/components/results/card-preview";

const ICON: Record<Artifact["kind"], string> = { image: "🖼", video: "▶", pdf: "📄", table: "▦", html: "◧", text: "≡" };

export function formatSize(n?: number): string {
  if (n === undefined) return "";
  if (n < 1024) return `${n} B`;
  if (n < 1024 * 1024) return `${(n / 1024).toFixed(1)} KB`;
  return `${(n / 1024 / 1024).toFixed(1)} MB`;
}

export function formatStamp(ts?: number): string {
  if (!ts) return "";
  const d = new Date(ts * 1000);
  const p = (n: number) => String(n).padStart(2, "0");
  const clock = `${p(d.getHours())}:${p(d.getMinutes())}`;
  if (currentLang() === "zh") return `${d.getMonth() + 1}月${d.getDate()}日 ${clock}`;
  return `${d.toLocaleDateString("en-US", { month: "short", day: "numeric" })} ${clock}`;
}

/** Folder parts of each file, relative to the folder all the files share, so a flat result set shows no folders at all. */
export function relativeDirs(paths: string[]): string[][] {
  const dirs = paths.map((p) => p.replace(/\\/g, "/").split("/").slice(0, -1));
  if (!dirs.length) return [];
  let common = dirs[0].length;
  for (const d of dirs) {
    let i = 0;
    while (i < common && i < d.length && d[i] === dirs[0][i]) i++;
    common = i;
  }
  return dirs.map((d) => d.slice(common));
}

type Entry = { kind: "folder"; name: string; count: number; mtime: number } | { kind: "file"; file: Artifact };

/** The files and sub-folders directly inside `cwd` (a list of folder names from the root). */
export function listFolder(artifacts: Artifact[], cwd: string[]): Entry[] {
  const rel = relativeDirs(artifacts.map((a) => a.path));
  const folders = new Map<string, { count: number; mtime: number }>();
  const files: Entry[] = [];
  artifacts.forEach((a, i) => {
    const parts = rel[i];
    if (cwd.some((c, j) => parts[j] !== c)) return;
    if (parts.length === cwd.length) files.push({ kind: "file", file: a });
    else {
      const name = parts[cwd.length];
      const cur = folders.get(name) ?? { count: 0, mtime: 0 };
      folders.set(name, { count: cur.count + 1, mtime: Math.max(cur.mtime, a.mtime ?? 0) });
    }
  });
  return [...[...folders].map(([name, v]) => ({ kind: "folder" as const, name, ...v })), ...files];
}

/** The extension shown on a card that has no picture ("CSV", "DOCX"). */
function extension(name: string): string {
  const dot = name.lastIndexOf(".");
  return dot > 0 ? name.slice(dot + 1, dot + 6).toUpperCase() : "";
}

/**
 * Files produced by the task, as in AIPOCH's Files tab: grouped by the task that made them (each group folds), as cards with a
 * picture or a type label, or as rows; with a search box, a sort, a grid/list switch and a by-folder view. Select several in the
 * list view to download only those.
 */
export function ResultsPanel({
  artifacts: allArtifacts,
  groups: allGroups,
  onOpen,
  onViewSource,
  onDetails,
  onRefresh,
}: {
  artifacts: Artifact[];
  /** The same files grouped by the task that made them. Without it the panel shows folders only. */
  groups?: ArtifactGroup[];
  onOpen?: (a: Artifact) => void;
  onViewSource?: (a: Artifact) => void;
  onDetails?: (a: Artifact) => void;
  onRefresh?: () => void;
}) {
  const { t } = useI18n();
  const ctxPreview = usePreview();
  // Results (what the answer names, documents, pictures) come first; the working files a run leaves behind are one tab away.
  const [scope, setScope] = useState<"final" | "intermediate" | "all">("final");
  const nFinal = allArtifacts.filter((a) => a.role !== "intermediate").length;
  const nWorking = allArtifacts.length - nFinal;
  const activeScope = scope === "intermediate" && nWorking === 0 ? "final" : scope;
  const inScope = (a: Artifact) => activeScope === "all" || (activeScope === "intermediate" ? a.role === "intermediate" : a.role !== "intermediate");
  const artifacts = useMemo(() => allArtifacts.filter(inScope), [allArtifacts, activeScope]); // eslint-disable-line react-hooks/exhaustive-deps
  const groups = useMemo(() => allGroups?.map((g) => ({ ...g, artifacts: g.artifacts.filter(inScope) })).filter((g) => g.artifacts.length > 0), [allGroups, activeScope]); // eslint-disable-line react-hooks/exhaustive-deps
  const [query, setQuery] = useState("");
  const [newestFirst, setNewestFirst] = useState(true);
  const [grid, setGrid] = useState(true);
  const [by, setBy] = useState<"task" | "folder">("task");
  // Full screen: the tab fills the window, with larger cards.
  const [full, setFull] = useState(false);
  const [folded, setFolded] = useState<Record<string, boolean>>({});
  const [cwd, setCwd] = useState<string[]>([]);
  const [chosen, setChosen] = useState<string[]>([]);
  const [zipError, setZipError] = useState<string | null>(null);

  useEffect(() => {
    if (!full) return;
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && setFull(false);
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [full]);

  const q = query.trim().toLowerCase();
  const byTask = by === "task" && Boolean(groups?.length);
  const byTime = (a: Artifact, b: Artifact) => ((a.mtime ?? 0) - (b.mtime ?? 0)) * (newestFirst ? -1 : 1);

  const entries = useMemo(() => {
    const rows = (q ? artifacts.filter((a) => a.name.toLowerCase().includes(q)).map((file) => ({ kind: "file" as const, file })) : listFolder(artifacts, cwd)) as Entry[];
    const time = (e: Entry) => (e.kind === "file" ? (e.file.mtime ?? 0) : e.mtime);
    return [...rows].sort((a, b) => (a.kind === b.kind ? (time(a) - time(b)) * (newestFirst ? -1 : 1) : a.kind === "folder" ? -1 : 1));
  }, [artifacts, q, newestFirst, cwd]);
  const taskGroups = useMemo(
    () =>
      (groups ?? [])
        .map((g) => ({ ...g, artifacts: g.artifacts.filter((a) => !q || a.name.toLowerCase().includes(q)).sort(byTime) }))
        .filter((g) => g.artifacts.length > 0)
        .sort((a, b) => (a.time - b.time) * (newestFirst ? -1 : 1)),
    // byTime only depends on newestFirst
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [groups, q, newestFirst],
  );
  const files = byTask ? taskGroups.flatMap((g) => g.artifacts) : entries.flatMap((e) => (e.kind === "file" ? [e.file] : []));
  const validChosen = chosen.filter((p) => artifacts.some((a) => a.path === p));

  const toggle = (path: string) => setChosen((c) => (c.includes(path) ? c.filter((x) => x !== path) : [...c, path]));
  const download = async (paths: string[]) => {
    setZipError(null);
    try {
      await downloadZip(paths);
    } catch (e) {
      setZipError(e instanceof Error ? e.message : String(e));
    }
  };

  const previewFn = onOpen ?? ctxPreview;
  const open = (file: Artifact) => (ev: React.MouseEvent) => {
    if (previewFn && !ev.ctrlKey && !ev.metaKey) {
      ev.preventDefault();
      previewFn(file);
    }
  };

  /** A card: a picture (or the file type), the name, its size and age, and the two actions that matter. */
  const card = (file: Artifact) => (
    <li key={file.path} className="group overflow-hidden rounded-lg border border-line bg-card hover:border-accent">
      <a href={fileUrl(file.path)} target="_blank" rel="noreferrer" title={file.name} onClick={open(file)} className="block">
        {file.kind === "image" ? (
          // eslint-disable-next-line @next/next/no-img-element
          <img src={fileUrl(file.path)} alt={file.name} className={`${full ? "h-40" : "h-24"} w-full bg-white object-cover`} />
        ) : (
          <CardPreviewBox
            file={file}
            tall={full}
            fallback={
              <span className={`grid ${full ? "h-40" : "h-24"} place-items-center bg-paper-2 text-center`}>
                <span className="text-2xl text-soft" aria-hidden="true">{ICON[file.kind]}</span>
                <span className="text-xs font-semibold tracking-wide text-soft">{extension(file.name)}</span>
              </span>
            }
          />
        )}
        <span className="block truncate px-2.5 pt-1.5 text-sm">{file.name}</span>
        <span className="block px-2.5 pb-1 text-xs text-soft">
          {formatSize(file.size)}
          {file.mtime ? ` · ${formatStamp(file.mtime)}` : ""}
        </span>
      </a>
      <div className="flex items-center gap-3 px-2.5 pb-1.5 text-xs text-soft">
        {onDetails && (
          <button type="button" onClick={() => onDetails(file)} title={t("Versions, provenance and comments")} aria-label={t("Open details of {name}", { name: file.name })} className="hover:text-accent">
            {t("Details")}
          </button>
        )}
        <a href={downloadUrl(file.path)} title={t("Download")} aria-label={t("Download {name}", { name: file.name })} className="ml-auto hover:text-accent">
          ⤓
        </a>
      </div>
    </li>
  );

  /** A row: a checkbox, the name, and every action (details, the step that made it, download, the file's own actions). */
  const row = (file: Artifact) => (
    <li key={file.path} className="group rounded-lg border border-transparent px-1.5 py-1.5 hover:border-line hover:bg-card">
      <div className="flex items-center gap-2">
        <input
          type="checkbox"
          checked={validChosen.includes(file.path)}
          onChange={() => toggle(file.path)}
          aria-label={t("Select {name}", { name: file.name })}
          className="h-3.5 w-3.5 shrink-0 accent-[var(--accent)]"
        />
        <span className="w-4 shrink-0 text-center text-soft" aria-hidden="true">
          {ICON[file.kind]}
        </span>
        <a href={fileUrl(file.path)} target="_blank" rel="noreferrer" className="min-w-0 flex-1 truncate text-sm" title={file.name} onClick={open(file)}>
          {file.name}
        </a>
        {onDetails && (
          <button type="button" onClick={() => onDetails(file)} title={t("Versions, provenance and comments")} aria-label={t("Open details of {name}", { name: file.name })} className="shrink-0 text-xs text-soft hover:text-accent">
            {t("Details")}
          </button>
        )}
        {onViewSource && (
          <button type="button" onClick={() => onViewSource(file)} title={t("See the step in the working trace that produced it")} aria-label={t("Show source step")} className="shrink-0 text-soft hover:text-accent">
            ⌕
          </button>
        )}
        <a href={downloadUrl(file.path)} title={t("Download")} aria-label={t("Download {name}", { name: file.name })} className="shrink-0 text-soft hover:text-accent">
          ⤓
        </a>
      </div>
      <div className="ml-10 text-xs text-soft">
        {formatStamp(file.mtime)}
        {file.size !== undefined && ` · ${formatSize(file.size)}`}
      </div>
      <div className="ml-10 mt-0.5">
        <FileActions path={file.path} compact />
      </div>
      {file.kind === "image" && (
        <a href={fileUrl(file.path)} target="_blank" rel="noreferrer" onClick={open(file)} className="ml-10 mt-1 hidden group-hover:block">
          {/* eslint-disable-next-line @next/next/no-img-element */}
          <img src={fileUrl(file.path)} alt={file.name} className="max-h-32 rounded border border-line bg-white" />
        </a>
      )}
    </li>
  );

  const gridCls = full ? "grid grid-cols-[repeat(auto-fill,minmax(200px,1fr))] gap-3" : "grid grid-cols-2 gap-2";
  const list = (items: Artifact[]) =>
    grid ? <ul className={gridCls}>{items.map(card)}</ul> : <ul className="space-y-0.5">{items.map(row)}</ul>;

  const tool = "shrink-0 rounded-md border border-line bg-card px-2 py-1 text-xs text-soft hover:border-accent disabled:opacity-40";
  return (
    <div className={full ? "fixed inset-0 z-50 overflow-y-auto bg-panel p-5" : undefined}>
      {full && (
        <div className="mb-3 flex items-center justify-between">
          <h2 className="font-serif text-lg font-semibold">{t("Files")}</h2>
          <button type="button" onClick={() => setFull(false)} className="rounded-md border border-line px-2.5 py-1 text-sm hover:border-accent">
            {t("Close")} (Esc)
          </button>
        </div>
      )}
      {zipError && <p className="mb-1 text-xs text-warn">{zipError}</p>}
      {nWorking > 0 && (
        <div role="radiogroup" aria-label={t("Which files")} className="mb-2 flex w-fit overflow-hidden rounded-md border border-line text-xs">
          {([["final", t("Results"), nFinal], ["intermediate", t("Working files"), nWorking], ["all", t("All"), allArtifacts.length]] as const).map(([id, label, n]) => (
            <button
              key={id}
              type="button"
              role="radio"
              aria-checked={scope === id}
              onClick={() => setScope(id)}
              title={id === "intermediate" ? t("Search results, run traces, scripts and caches that the task wrote on the way") : undefined}
              className={`px-2.5 py-1 ${scope === id ? "bg-accent text-white dark:text-black" : "bg-card text-soft hover:text-ink"}`}
            >
              {label} <span className="tabular-nums">{n}</span>
            </button>
          ))}
        </div>
      )}
      <div className="mb-2 flex items-center gap-1.5">
        {onRefresh && (
          <button type="button" onClick={onRefresh} title={t("Refresh results")} aria-label={t("Refresh results")} className={tool}>
            ↻
          </button>
        )}
        <input
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          placeholder={t("Filter files…")}
          aria-label={t("Filter files")}
          className="min-w-0 flex-1 rounded-md border border-line bg-card px-2.5 py-1 text-sm outline-none focus:border-accent"
        />
        {groups && groups.length > 0 && (
          <button type="button" onClick={() => setBy(by === "task" ? "folder" : "task")} title={t("Group the files by task or by folder")} className={tool}>
            {by === "task" ? t("By task") : t("By folder")}
          </button>
        )}
        <button type="button" onClick={() => setNewestFirst((v) => !v)} title={t("Sort by time")} className={tool}>
          {t("Time")} {newestFirst ? "↓" : "↑"}
        </button>
        <button type="button" onClick={() => setGrid((g) => !g)} title={grid ? t("Switch to list") : t("Switch to grid")} aria-pressed={grid} className={tool}>
          {grid ? "▤" : "▦"}
        </button>
        <button type="button" onClick={() => setFull((v) => !v)} title={full ? t("Leave full screen") : t("Full screen")} aria-label={full ? t("Leave full screen") : t("Full screen")} aria-pressed={full} className={tool}>
          ⤢
        </button>
        <button
          type="button"
          disabled={!artifacts.length}
          onClick={() => download(validChosen.length ? validChosen : files.length ? files.map((f) => f.path) : artifacts.map((a) => a.path))}
          title={validChosen.length ? t("Download the {n} selected files (zip)", { n: validChosen.length }) : t("Download all (zip)")}
          className={tool}
        >
          ⤓{validChosen.length > 0 && <span className="ml-0.5">{validChosen.length}</span>}
        </button>
      </div>

      {!byTask && (cwd.length > 0 || artifacts.length > 0) && !query && (
        <nav aria-label={t("Folders")} className="mb-1.5 flex flex-wrap items-center gap-1 text-xs text-soft">
          <button type="button" onClick={() => setCwd([])} title={t("Back to root")} aria-label={t("Root")} className="hover:text-accent">
            ⌂
          </button>
          {cwd.map((name, i) => (
            <span key={`${name}-${i}`} className="flex items-center gap-1">
              ›
              <button type="button" onClick={() => setCwd(cwd.slice(0, i + 1))} className="hover:text-accent">
                {name}
              </button>
            </span>
          ))}
        </nav>
      )}

      {artifacts.length === 0 ? (
        <p className="text-sm text-soft">{t("Generated figures, tables and files appear here.")}</p>
      ) : byTask ? (
        taskGroups.length === 0 ? (
          <p className="text-sm text-soft">{t("No matching files.")}</p>
        ) : (
          <div className="space-y-4">
            {taskGroups.map((g) => (
              <section key={g.id}>
                <button
                  type="button"
                  onClick={() => setFolded((f) => ({ ...f, [g.id]: !f[g.id] }))}
                  aria-expanded={!folded[g.id]}
                  className="mb-1.5 flex w-full items-center gap-1.5 text-left text-sm font-medium"
                >
                  <span aria-hidden="true" className="text-xs text-soft">{folded[g.id] ? "▸" : "▾"}</span>
                  <span className="min-w-0 flex-1 truncate">{g.title}</span>
                  <span className="shrink-0 text-xs font-normal text-soft">{g.artifacts.length === 1 ? t("1 file") : t("{n} files", { n: g.artifacts.length })}</span>
                </button>
                {!folded[g.id] && list(g.artifacts)}
              </section>
            ))}
          </div>
        )
      ) : entries.length === 0 ? (
        <p className="text-sm text-soft">{t("No matching files.")}</p>
      ) : (
        <ul className={grid ? gridCls : "space-y-0.5"}>
          {entries.map((e) =>
            e.kind === "folder" ? (
              <li key={`d-${e.name}`}>
                {grid ? (
                  <button type="button" onClick={() => setCwd([...cwd, e.name])} className="grid h-full w-full place-items-center rounded-lg border border-line bg-card p-3 text-sm hover:border-accent">
                    <span className="text-2xl text-soft">📁</span>
                    <span className="max-w-full truncate">{e.name}</span>
                    <span className="text-xs text-soft">{e.count === 1 ? t("1 file") : t("{n} files", { n: e.count })}</span>
                  </button>
                ) : (
                  <button type="button" onClick={() => setCwd([...cwd, e.name])} className="flex w-full items-center gap-2 rounded-lg px-1.5 py-1.5 text-left text-sm hover:bg-card">
                    <span className="w-4 shrink-0 text-center text-soft" aria-hidden="true">
                      📁
                    </span>
                    <span className="min-w-0 flex-1 truncate">{e.name}</span>
                    <span className="shrink-0 text-xs text-soft">{e.count}</span>
                    <span className="text-soft">›</span>
                  </button>
                )}
              </li>
            ) : grid ? (
              card(e.file)
            ) : (
              row(e.file)
            ),
          )}
        </ul>
      )}
    </div>
  );
}
