"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  deleteUpload,
  downloadZip,
  downloadUrl,
  fileUrl,
  getProjectGenerated,
  getProjectSessionUploads,
  getProjectSettings,
  listProjects,
  listUploads,
  putProjectSettings,
  uploadFile,
  type GeneratedFile,
  type Project,
  type ProjectSettings,
  type SessionUpload,
  type Upload,
} from "@/lib/api";
import { formatSize } from "@/components/results/results-panel";
import { Icon } from "@/components/ui/icon";
import { alertError, btnPrimary, btnSmall, inputCls } from "@/components/settings/ui";
import { useI18n } from "@/lib/i18n";
import { relativeTime } from "@/lib/time";
import { groupByTask } from "@/lib/file-groups";
import { canPreview, extOf, htmlThumbDoc, splitLine } from "@/lib/card-preview";
import { PreviewFrame } from "@/components/results/preview-frame";
import { OfficeView } from "@/components/results/office-view";
import { PdfPane } from "@/components/results/pdf-review";
import { isSpreadsheet } from "@/lib/sheet-grid";
import { neighbour, previewKind } from "@/lib/previewable";
import { artifactRole } from "@/lib/artifact-role";
import { classOf, countByClass, extension, FILE_CLASSES, filterFiles, sortFiles, totalSize, type FileClass, type FileSort } from "@/lib/file-kinds";

/** The folder name of a project's own uploads (kept apart from the conversations' folders). */
const projectScope = (pid: string) => `project-${pid}`;
const CLASS_LABEL: Record<FileClass, string> = { image: "Images", table: "Tables and data", document: "Documents", code: "Code", other: "Other" };
type Tab = "uploads" | "artifacts";
type View = "list" | "grid";

type Entry = { key: string; name: string; path: string; size: number | null; time: number | null; upload?: Upload; output?: GeneratedFile; session?: { id: string; title: string } };

const SHOWN_ROWS = 200;
const TASKS_PER_PAGE = 25; // tasks drawn at first, and added by each press of Show more

/** The inside of a small table, text or web page file, read when the preview opens. A table shows its first rows; a page is drawn without scripts or network. */
function TextPreview({ entry }: { entry: Entry }) {
  const { t } = useI18n();
  const [text, setText] = useState<string | null>(null);
  const [failed, setFailed] = useState(false);
  const ext = extOf(entry.name);

  useEffect(() => {
    let alive = true;
    fetch(fileUrl(entry.path))
      .then((r) => (r.ok ? r.text() : Promise.reject(new Error(String(r.status)))))
      .then((x) => alive && setText(x))
      .catch(() => alive && setFailed(true));
    return () => {
      alive = false;
    };
  }, [entry.path]);

  if (failed) return <p className="p-6 text-sm text-soft">{t("This file cannot be shown here. Download it to open it.")}</p>;
  if (text === null) return <p className="p-6 text-sm text-soft">{t("Loading…")}</p>;
  if (ext === "html" || ext === "htm") return <iframe sandbox="" srcDoc={htmlThumbDoc(text)} title={entry.name} className="h-full min-h-[12rem] w-full rounded-md border border-line bg-white" />;
  if (ext === "csv" || ext === "tsv") {
    const lines = text.split(/\r?\n/).filter((l) => l.trim());
    // A .csv written with tabs (the agent's tools sometimes do) is still read as a table: the delimiter is the one the header line has more of.
    const head = lines[0] ?? "";
    const delimiter = ext === "tsv" || head.split("\t").length > head.split(",").length ? "\t" : ",";
    const rows = lines.slice(0, SHOWN_ROWS + 1).map((l) => splitLine(l, delimiter));
    return (
      <div className="flex h-full min-h-0 flex-col">
        <div className="min-h-0 flex-1 overflow-auto rounded-md border border-line bg-card">
          <table className="w-full text-xs">
            <thead className="sticky top-0 bg-paper-2">
              <tr>
                {rows[0]?.map((c, j) => (
                  <th key={j} className="whitespace-nowrap px-2 py-1 text-left font-semibold">
                    {c}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {rows.slice(1).map((r, i) => (
                <tr key={i} className="border-t border-line/60">
                  {r.map((c, j) => (
                    <td key={j} className="max-w-[20rem] truncate px-2 py-1" title={c}>
                      {c}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <p className="mt-2 text-xs text-soft">{t("{shown} of {total} rows", { shown: Math.min(SHOWN_ROWS, lines.length - 1), total: Math.max(0, lines.length - 1) })}</p>
      </div>
    );
  }
  return <pre className="h-full overflow-auto whitespace-pre-wrap break-words rounded-md border border-line bg-card p-3 font-mono text-xs">{text}</pre>;
}

/**
 * The project's files in one place: what the project holds (uploaded for it; every task in the project can use them) and what its tasks
 * produced (grouped by task). Filter by kind, search, sort, look at a file without leaving the page, and drop files anywhere to upload.
 */
export default function FilesPage() {
  const { t } = useI18n();
  const [id, setId] = useState<string | null>(null);
  const [projects, setProjects] = useState<Project[]>([]);
  const [settings, setSettings] = useState<ProjectSettings | null>(null);
  const [uploads, setUploads] = useState<Upload[]>([]);
  const [generated, setGenerated] = useState<GeneratedFile[]>([]);
  const [sessionUploads, setSessionUploads] = useState<SessionUpload[]>([]);
  const [session, setSession] = useState("");
  const [tab, setTab] = useState<Tab>("artifacts");
  const [query, setQuery] = useState("");
  const [cls, setCls] = useState<FileClass | "">("");
  const [sort, setSort] = useState<FileSort>("new");
  const [view, setView] = useState<View>("list");
  const [busy, setBusy] = useState(false);
  const [dragging, setDragging] = useState(false);
  const [preview, setPreview] = useState<Entry | null>(null);
  const [full, setFull] = useState(false); // the preview fills the page
  // the files ticked for a zip download (by path)
  const [picked, setPicked] = useState<Set<string>>(new Set());
  // The tasks of the generated files that the person folded away (by session id).
  const [folded, setFolded] = useState<Record<string, boolean>>({});
  const [taskPages, setTaskPages] = useState(1); // how many pages of tasks are drawn (TASKS_PER_PAGE each)
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async (pid: string) => {
    try {
      const [ps, cfg, ups, gen, inChat] = await Promise.all([
        listProjects(),
        getProjectSettings(pid),
        listUploads(),
        getProjectGenerated(pid),
        getProjectSessionUploads(pid).catch(() => ({ files: [] as SessionUpload[] })),
      ]);
      setProjects(ps);
      setSettings(cfg);
      setUploads(ups);
      setGenerated(gen.files);
      setSessionUploads(inChat.files);
      setError(null);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    }
  }, []);

  useEffect(() => {
    const timer = setTimeout(() => {
      const pid = new URLSearchParams(window.location.search).get("project") || "quick";
      setId(pid);
      load(pid);
    }, 0);
    return () => clearTimeout(timer);
  }, [load]);

  const switchProject = (pid: string) => {
    setId(pid);
    setSettings(null);
    setCls("");
    setSession("");
    window.history.replaceState(null, "", `/files?project=${encodeURIComponent(pid)}`);
    load(pid);
  };

  const scope = id ? projectScope(id) : "";

  // The project's uploads: the files of its own folder, plus any file the project already uses from an older upload.
  const uploadEntries = useMemo<Entry[]>(() => {
    const own = uploads
      .filter((u) => u.scope === scope || (settings?.files ?? []).includes(u.rel ?? ""))
      .map((u) => ({ key: `u:${u.scope}/${u.name}`, name: u.name, path: u.path, size: u.size ?? null, time: u.mtime ?? null, upload: u }));
    const seen = new Set(own.map((e) => e.key));
    // what the sessions of this project received in their chat boxes (files and pictures), each with its session
    const inChat = sessionUploads
      .filter((u) => !seen.has(`u:${u.scope}/${u.name}`))
      .map((u) => ({ key: `u:${u.scope}/${u.name}`, name: u.name, path: u.path, size: u.size ?? null, time: u.mtime ?? null, upload: u, session: { id: u.session_id, title: u.session_title } }));
    return [...own, ...inChat];
  }, [uploads, settings, scope, sessionUploads]);
  // Results come first; the working files a run leaves behind (search results, run traces, scripts) are one switch away.
  const [roleScope, setRoleScope] = useState<"final" | "intermediate" | "all">("final");
  const allOutputs = useMemo<Entry[]>(
    () => generated.map((f) => ({ key: `o:${f.path}`, name: f.name, path: f.path, size: f.size, time: f.time, output: f, session: { id: f.session_id, title: f.session_title } })),
    [generated],
  );
  const roleOf = useCallback((e: Entry) => artifactRole({ name: e.name, path: e.path }, Boolean(e.output?.mentioned), Boolean(e.output?.task_named)), []);
  const nFinal = useMemo(() => allOutputs.filter((e) => roleOf(e) === "final").length, [allOutputs, roleOf]);
  const outputEntries = useMemo(() => (roleScope === "all" ? allOutputs : allOutputs.filter((e) => (roleOf(e) === "final") === (roleScope === "final"))), [allOutputs, roleScope, roleOf]);
  const everything = tab === "uploads" ? uploadEntries : outputEntries;
  // the sessions that have files here, for the filter
  const sessions = useMemo(() => {
    const m = new Map<string, string>();
    for (const e of everything) if (e.session?.id) m.set(e.session.id, e.session.title || e.session.id);
    return [...m.entries()].map(([sid, title]) => ({ id: sid, title }));
  }, [everything]);
  const all = useMemo(() => (session ? everything.filter((e) => e.session?.id === session) : everything), [everything, session]);
  const counts = useMemo(() => countByClass(all), [all]);
  const shown = useMemo(() => sortFiles(filterFiles(all, cls, query, (e) => e.output?.session_title ?? ""), sort), [all, cls, query, sort]);

  const save = async (files: string[]) => {
    if (!id || !settings) return;
    const next = await putProjectSettings(id, { ...settings, files });
    setSettings(next);
  };

  const onUpload = async (list: FileList | File[] | null) => {
    const files = list ? Array.from(list) : [];
    if (!id || !settings || files.length === 0) return;
    setBusy(true);
    setError(null);
    try {
      const added: string[] = [];
      for (const f of files) {
        const row = await uploadFile(f, scope);
        if (row.rel) added.push(row.rel);
      }
      await save([...new Set([...settings.files, ...added])]);
      setUploads(await listUploads());
      setTab("uploads");
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  };

  // A file of the project's own folder is deleted; a file uploaded elsewhere is only taken out of this project.
  const remove = async (u: Upload) => {
    if (!settings) return;
    const own = u.scope === scope;
    const message = own ? t("Delete “{name}”? It is removed from this project and from disk.", { name: u.name }) : t("Take “{name}” out of this project? The file itself is kept.", { name: u.name });
    if (!window.confirm(message)) return;
    try {
      if (own) await deleteUpload(u.name, scope);
      await save(settings.files.filter((x) => x !== u.rel));
      setUploads(await listUploads());
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    }
  };

  // The files that can be looked at, in the order they are on the page: Up/Left and Down/Right in the preview move through them (Esc closes it).
  const order = useRef<Entry[]>([]);
  useEffect(() => {
    if (!preview) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") return full ? setFull(false) : setPreview(null);
      const target = e.target as HTMLElement | null;
      if (target && ["INPUT", "TEXTAREA", "SELECT"].includes(target.tagName)) return;
      const sideways = e.key === "ArrowLeft" || e.key === "ArrowRight";
      if (sideways && target?.tagName === "VIDEO") return; // the video's own seek keys
      const step = e.key === "ArrowDown" || e.key === "ArrowRight" ? 1 : e.key === "ArrowUp" || e.key === "ArrowLeft" ? -1 : 0;
      if (!step) {
        if ((e.key === "f" || e.key === "F") && !(target && target.isContentEditable)) setFull((v) => !v);
        return;
      }
      const here = order.current.findIndex((x) => x.path === preview.path);
      const to = neighbour(order.current.length, here, step);
      if (to === null) return;
      e.preventDefault();
      setPreview(order.current[to]);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [preview, full]);

  if (!id) return null;
  if (!settings && !error) return <div className="p-8 text-sm text-soft">{t("Loading…")}</div>;

  const name = (p: Project) => (p.default ? t(p.name) : p.name);
  const tabBtn = (v: Tab, label: string, n: number) => (
    <button
      key={v}
      type="button"
      role="tab"
      aria-selected={tab === v}
      onClick={() => {
        setTab(v);
        setSession(""); // the two lists have different sessions: a filter from one would hide everything in the other
      }}
      className={`-mb-px border-b-2 px-3 py-2 text-sm ${tab === v ? "border-accent font-medium text-ink" : "border-transparent text-soft hover:text-ink"}`}
    >
      {label} <span className="text-xs text-soft">{n}</span>
    </button>
  );
  const chip = (value: FileClass | "", label: string, n: number) => (
    <button
      key={value || "all"}
      type="button"
      aria-pressed={cls === value}
      onClick={() => setCls(value)}
      className={`rounded-full border px-2.5 py-0.5 text-xs ${cls === value ? "border-accent bg-accent-soft text-accent" : "border-line text-soft hover:border-accent"}`}
    >
      {label} <span className="opacity-70">{n}</span>
    </button>
  );
  const badge = (file: string) => (
    <span className="grid size-10 shrink-0 place-items-center rounded-md border border-line bg-paper-2 text-[10px] font-medium text-soft">{extension(file).slice(0, 4).toUpperCase() || "FILE"}</span>
  );
  const thumb = (e: Entry, size: string) =>
    classOf(e.name) === "image" ? (
      // eslint-disable-next-line @next/next/no-img-element
      <img src={fileUrl(e.path)} alt="" loading="lazy" className={`${size} shrink-0 rounded-md border border-line object-cover`} />
    ) : (
      badge(e.name)
    );
  const viewable = (e: Entry) => classOf(e.name) === "image" || extension(e.name) === "pdf" || previewKind(e.name) === "office" || previewKind(e.name) === "video" || canPreview({ name: e.name, size: e.size ?? undefined });

  const actions = (e: Entry) => (
    <div className="flex shrink-0 items-center gap-1.5">
      {viewable(e) && (
        <button type="button" onClick={() => setPreview(e)} className={btnSmall}>
          {t("Preview")}
        </button>
      )}
      <a href={downloadUrl(e.path)} className={btnSmall}>
        {t("Download")}
      </a>
      {e.upload && (
        <button type="button" onClick={() => remove(e.upload!)} className={btnSmall}>
          {e.upload.scope === scope ? t("Delete") : t("Remove from project")}
        </button>
      )}
    </div>
  );

  const tick = (e: Entry, cls = "") => (
    <input
      type="checkbox"
      aria-label={t("Select {name}", { name: e.name })}
      checked={picked.has(e.path)}
      onChange={() =>
        setPicked((s) => {
          const n = new Set(s);
          if (n.has(e.path)) n.delete(e.path);
          else n.add(e.path);
          return n;
        })
      }
      className={cls}
    />
  );

  const row = (e: Entry) => (
    <li key={e.key} className={`flex items-center justify-between gap-3 px-4 py-2 text-sm ${picked.has(e.path) ? "bg-accent-soft" : ""}`}>
      <div className="flex min-w-0 items-center gap-3">
        {tick(e)}
        {thumb(e, "size-10")}
        <div className="min-w-0">
          {viewable(e) ? (
            <button type="button" onClick={() => setPreview(e)} className="block max-w-full truncate text-left hover:text-accent hover:underline" title={t("Preview")}>
              {e.name}
            </button>
          ) : (
            <p className="truncate">{e.name}</p>
          )}
          <p className="text-xs text-soft">
            {e.upload ? (e.session ? t("Uploaded in session: {title}", { title: e.session.title || e.session.id }) : e.upload.scope === scope ? t("Uploaded to this project") : t("Used by this project")) : t(CLASS_LABEL[classOf(e.name)])}
            {e.size !== null ? ` · ${formatSize(e.size)}` : ""}
            {e.time ? ` · ${relativeTime(e.time)}` : ""}
          </p>
        </div>
      </div>
      {actions(e)}
    </li>
  );

  const card = (e: Entry) => (
    <li key={e.key} className={`relative flex flex-col overflow-hidden rounded-xl border bg-card ${picked.has(e.path) ? "border-accent" : "border-line"}`}>
      {tick(e, "absolute left-2 top-2 z-10 size-4")}
      <button type="button" onClick={() => (viewable(e) ? setPreview(e) : undefined)} className="grid h-32 place-items-center overflow-hidden bg-paper-2" aria-label={t("Preview")}>
        {classOf(e.name) === "image" ? (
          // eslint-disable-next-line @next/next/no-img-element
          <img src={fileUrl(e.path)} alt="" loading="lazy" className="size-full object-cover" />
        ) : (
          <span className="text-lg font-semibold text-soft">{extension(e.name).toUpperCase() || "FILE"}</span>
        )}
      </button>
      <div className="min-w-0 space-y-1.5 p-3">
        <p className="truncate text-sm font-medium" title={e.name}>
          {e.name}
        </p>
        <p className="text-xs text-soft">
          {e.size !== null ? formatSize(e.size) : ""}
          {e.time ? ` · ${relativeTime(e.time)}` : ""}
        </p>
        {actions(e)}
      </div>
    </li>
  );

  const groups = tab === "artifacts" ? groupByTask(shown.map((e) => e.output!).filter(Boolean)) : [];
  // Every task's files are in the list (hundreds of tasks): the tasks are drawn a page at a time, so the page stays quick.
  const visibleGroups = groups.slice(0, taskPages * TASKS_PER_PAGE);
  const byPath = new Map(shown.map((e) => [e.path, e]));
  order.current = (tab === "artifacts" ? visibleGroups.flatMap((g) => g.files.map((f) => byPath.get(f.path)).filter((e): e is Entry => Boolean(e))) : shown).filter(viewable);
  const previewAt = order.current.findIndex((x) => x.path === preview?.path);

  return (
    <div
      className="relative h-full overflow-y-auto"
      onDragOver={(e) => {
        if (e.dataTransfer.types.includes("Files")) {
          e.preventDefault();
          setDragging(true);
        }
      }}
      onDragLeave={(e) => e.currentTarget === e.target && setDragging(false)}
      onDrop={(e) => {
        e.preventDefault();
        setDragging(false);
        onUpload(e.dataTransfer.files);
      }}
    >
      <div className="mx-auto max-w-5xl px-6 py-6">
        <div className="flex flex-wrap items-end justify-between gap-3">
          <div>
            <p className="text-xs tracking-wider text-soft">{t("Files")}</p>
            <div className="mt-1 flex flex-wrap items-center gap-3">
              <select value={id} onChange={(e) => switchProject(e.target.value)} aria-label={t("Project")} className="max-w-[18rem] truncate bg-transparent font-serif text-2xl font-semibold outline-none">
                {projects.map((p) => (
                  <option key={p.id} value={p.id}>
                    {name(p)}
                  </option>
                ))}
              </select>
            </div>
            <p className="mt-1 text-xs text-soft">
              {t("{up} uploaded · {out} task outputs · {size}", { up: uploadEntries.length, out: outputEntries.length, size: formatSize(totalSize(uploadEntries) + totalSize(outputEntries)) || "0 B" })}
            </p>
          </div>
          <label className={`${btnPrimary} cursor-pointer ${busy ? "opacity-50" : ""}`}>
            {busy ? t("Uploading…") : t("＋ Upload")}
            <input type="file" multiple className="hidden" disabled={busy || !settings} onChange={(e) => onUpload(e.target.files)} />
          </label>
        </div>

        <div role="tablist" aria-label={t("Files")} className="mt-5 flex gap-1 border-b border-line">
          {tabBtn("artifacts", t("Task outputs"), nFinal)}
          {tabBtn("uploads", t("Uploaded files"), uploadEntries.length)}
        </div>
        <p className="mt-2 text-xs text-soft">
          {tab === "uploads"
            ? t("Files uploaded for this project. Every task in the project can use them. Drop files anywhere on this page to upload.")
            : t("Everything the tasks of this project produced: charts, tables, reports and other result files.")}
        </p>

        <div className="mt-3 flex flex-wrap items-center gap-2">
          {tab === "artifacts" && allOutputs.length > nFinal && (
            <div role="radiogroup" aria-label={t("Which files")} className="flex overflow-hidden rounded-md border border-line text-xs">
              {([["final", t("Results"), nFinal], ["intermediate", t("Working files"), allOutputs.length - nFinal], ["all", t("All"), allOutputs.length]] as const).map(([id, label, n]) => (
                <button
                  key={id}
                  type="button"
                  role="radio"
                  aria-checked={roleScope === id}
                  onClick={() => setRoleScope(id)}
                  title={id === "intermediate" ? t("Search results, run traces, scripts and caches that the task wrote on the way") : undefined}
                  className={`px-2.5 py-1.5 ${roleScope === id ? "bg-accent text-white dark:text-black" : "bg-card text-soft hover:text-ink"}`}
                >
                  {label} <span className="tabular-nums">{n}</span>
                </button>
              ))}
            </div>
          )}
          <input value={query} onChange={(e) => setQuery(e.target.value)} placeholder={t("Search files")} aria-label={t("Search files")} className={`${inputCls} !w-56`} />
          {sessions.length > 0 && (
            <select value={session} onChange={(e) => setSession(e.target.value)} aria-label={t("Session")} className={`${inputCls} !w-auto max-w-[16rem] !py-1 text-xs`}>
              <option value="">{t("All sessions")}</option>
              {sessions.map((s) => (
                <option key={s.id} value={s.id}>
                  {s.title}
                </option>
              ))}
            </select>
          )}
          <div className="flex flex-wrap gap-1.5">
            {chip("", t("All"), all.length)}
            {FILE_CLASSES.filter((c) => counts[c] > 0).map((c) => chip(c, t(CLASS_LABEL[c]), counts[c]))}
          </div>
          <div className="ml-auto flex items-center gap-2">
            <select value={sort} onChange={(e) => setSort(e.target.value as FileSort)} aria-label={t("Sort by")} className={`${inputCls} !w-auto !py-1 text-xs`}>
              <option value="new">{t("Newest first")}</option>
              <option value="name">{t("Name")}</option>
              <option value="size">{t("Largest first")}</option>
            </select>
            <div className="flex rounded-md border border-line" role="group" aria-label={t("View")}>
              {(["list", "grid"] as View[]).map((v) => (
                <button
                  key={v}
                  type="button"
                  aria-pressed={view === v}
                  aria-label={v === "list" ? t("List view") : t("Grid view")}
                  title={v === "list" ? t("List view") : t("Grid view")}
                  onClick={() => setView(v)}
                  className={`grid size-7 place-items-center text-xs ${view === v ? "bg-card text-ink" : "text-soft hover:text-ink"}`}
                >
                  {v === "list" ? "☰" : "▦"}
                </button>
              ))}
            </div>
          </div>
        </div>

        {error && <p className={`mt-3 ${alertError}`}>{error}</p>}

        {picked.size > 0 && (
          <div className="mt-3 flex flex-wrap items-center gap-3 rounded-lg border border-accent/40 bg-accent-soft px-3 py-2 text-xs">
            <span className="font-medium text-accent">{t("{n} selected", { n: picked.size })}</span>
            <button type="button" onClick={() => setPicked(new Set(shown.map((e) => e.path)))} className="text-soft hover:text-ink">
              {t("Select all shown")}
            </button>
            <button type="button" onClick={() => setPicked(new Set())} className="text-soft hover:text-ink">
              {t("Clear")}
            </button>
            <button
              type="button"
              disabled={busy}
              onClick={() => {
                setBusy(true);
                downloadZip([...picked])
                  .catch((err) => setError(err instanceof Error ? err.message : String(err)))
                  .finally(() => setBusy(false));
              }}
              className="ml-auto rounded-md bg-accent px-3 py-1 text-white disabled:opacity-40 dark:text-black"
            >
              {t("Download as ZIP")}
            </button>
          </div>
        )}

        <div className="mt-4">
          {shown.length === 0 ? (
            <div className="rounded-xl border border-dashed border-line p-10 text-center text-sm text-soft">
              {query || cls ? t("No file matches.") : tab === "uploads" ? t("No uploaded files yet. Drop files here, or press Upload.") : t("Nothing generated yet. Files that tasks produce appear here.")}
            </div>
          ) : tab === "uploads" ? (
            view === "grid" ? (
              <ul className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-4">{shown.map(card)}</ul>
            ) : (
              <ul className="divide-y divide-line overflow-hidden rounded-xl border border-line bg-card">{shown.map(row)}</ul>
            )
          ) : (
            // Grouped by the task that made them: each task has a header that opens the task and folds its files.
            <div className="space-y-3">
              {visibleGroups.map((g) => (
                <section key={g.sessionId} className="overflow-hidden rounded-xl border border-line bg-card">
                  <div className="flex items-center justify-between gap-3 bg-paper-2 px-4 py-2 text-xs">
                    <button
                      type="button"
                      onClick={() => setFolded((v) => ({ ...v, [g.sessionId]: !v[g.sessionId] }))}
                      aria-expanded={!folded[g.sessionId]}
                      className="flex min-w-0 items-center gap-2 text-left font-medium text-ink"
                    >
                      <span aria-hidden="true" className="text-soft">
                        {folded[g.sessionId] ? "▸" : "▾"}
                      </span>
                      <span className="truncate">{g.title}</span>
                    </button>
                    <span className="flex shrink-0 items-center gap-3 text-soft">
                      <span>
                        {t("{n} files", { n: g.files.length })} · {relativeTime(g.time)}
                      </span>
                      <a href={`/?open=${encodeURIComponent(g.sessionId)}`} className="hover:text-accent">
                        {t("Open the task")}
                      </a>
                    </span>
                  </div>
                  {!folded[g.sessionId] &&
                    (view === "grid" ? (
                      <ul className="grid grid-cols-2 gap-3 p-3 sm:grid-cols-3 lg:grid-cols-4">{g.files.map((f) => byPath.get(f.path)).filter((e): e is Entry => Boolean(e)).map(card)}</ul>
                    ) : (
                      <ul className="divide-y divide-line">{g.files.map((f) => byPath.get(f.path)).filter((e): e is Entry => Boolean(e)).map(row)}</ul>
                    ))}
                </section>
              ))}
              {groups.length > visibleGroups.length && (
                <div className="flex items-center justify-center gap-3 py-2 text-xs text-soft">
                  <span>{t("{shown} of {total} tasks shown", { shown: visibleGroups.length, total: groups.length })}</span>
                  <button type="button" onClick={() => setTaskPages((n) => n + 1)} className={btnSmall}>
                    {t("Show more")}
                  </button>
                  <button type="button" onClick={() => setTaskPages(Math.ceil(groups.length / TASKS_PER_PAGE))} className={btnSmall}>
                    {t("Show all")}
                  </button>
                </div>
              )}
            </div>
          )}
        </div>
      </div>

      {dragging && (
        <div className="pointer-events-none absolute inset-0 z-20 grid place-items-center bg-accent-soft/80 text-accent">
          <p className="flex items-center gap-2 rounded-xl border border-dashed border-accent bg-panel px-6 py-4 text-sm font-medium">
            <Icon name="files" size={18} />
            {t("Drop to upload to this project")}
          </p>
        </div>
      )}

      {preview && (
        <PreviewFrame
          title={preview.name}
          full={full}
          onFull={setFull}
          onClose={() => {
            setPreview(null);
            setFull(false);
          }}
          nav={previewAt >= 0 ? { index: previewAt, total: order.current.length, onPrev: () => setPreview(order.current[previewAt - 1]), onNext: () => setPreview(order.current[previewAt + 1]) } : undefined}
          actions={
            <a href={downloadUrl(preview.path)} className={`${btnSmall} ml-1`}>
              {t("Download")}
            </a>
          }
        >
          {classOf(preview.name) === "image" ? (
            <div className="grid h-full place-items-center">
              {/* eslint-disable-next-line @next/next/no-img-element */}
              <img src={fileUrl(preview.path)} alt={preview.name} className="max-h-full max-w-full object-contain" />
            </div>
          ) : extension(preview.name) === "pdf" ? (
            <PdfPane key={preview.path} source={{ path: preview.path }} viewerUrl={fileUrl(preview.path)} title={preview.name} fill />
          ) : isSpreadsheet(preview.name) ? (
            <OfficeView key={preview.path} path={preview.path} name={preview.name} fill />
          ) : previewKind(preview.name) === "video" ? (
            // eslint-disable-next-line jsx-a11y/media-has-caption
            <video controls preload="metadata" src={fileUrl(preview.path)} className="mx-auto max-h-full w-full bg-black" />
          ) : previewKind(preview.name) === "office" ? (
            <OfficeView key={preview.path} path={preview.path} name={preview.name} fill />
          ) : (
            <TextPreview key={preview.path} entry={preview} />
          )}
        </PreviewFrame>
      )}
    </div>
  );
}
