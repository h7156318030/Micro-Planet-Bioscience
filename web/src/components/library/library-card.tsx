"use client";

import { useEffect, useState } from "react";
import { addLibrary, getLibraries, getModels, removeLibrary, reindexLibrary, searchLibraries, setModelRoles, type FileLibrary, type LibrarySearchHit } from "@/lib/api";
import { useI18n } from "@/lib/i18n";
import { Toggle, inputCls, cardBox } from "@/components/settings/ui";

/**
 * File libraries: folders on this computer that the agent can search and read. The user adds a folder by its path; the app indexes its
 * documents (PDF, Word, text, Markdown, CSV, HTML), and the agent then finds and reads them with library_search and library_read.
 * The switch below turns the agent's access on or off; with it off, the library tools are not offered at all.
 * Cloud drives are not connected here.
 */
export function LibraryCard() {
  const { t } = useI18n();
  const [libs, setLibs] = useState<FileLibrary[] | null>(null);
  const [access, setAccess] = useState<boolean | null>(null);
  const [path, setPath] = useState("");
  const [name, setName] = useState("");
  const [q, setQ] = useState("");
  const [hits, setHits] = useState<LibrarySearchHit[] | null>(null);
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);

  const load = () =>
    getLibraries()
      .then((r) => setLibs(r.libraries))
      .catch((e) => setMsg({ ok: false, text: e instanceof Error ? e.message : String(e) }));

  useEffect(() => {
    load();
    getModels()
      .then((m) => setAccess(m.roles.library_access))
      .catch((e) => setMsg({ ok: false, text: e instanceof Error ? e.message : String(e) }));
  }, []);

  const setAccessTo = (v: boolean) =>
    setModelRoles({ library_access: v })
      .then((m) => {
        setAccess(m.roles.library_access);
        setMsg({ ok: true, text: t("Saved. Applies from the next task.") });
      })
      .catch((e) => setMsg({ ok: false, text: e instanceof Error ? e.message : String(e) }));

  const act = async (fn: () => Promise<unknown>, ok: string) => {
    setBusy(true);
    setMsg(null);
    try {
      await fn();
      setMsg({ ok: true, text: ok });
      await load();
    } catch (e) {
      setMsg({ ok: false, text: e instanceof Error ? e.message : String(e) });
    } finally {
      setBusy(false);
    }
  };

  return (
    <section className={`mt-5 ${cardBox}`}>
      <h2 className="font-serif text-base font-semibold">{t("File libraries")}</h2>
      <p className="mt-1 text-sm text-soft">
        {t("Folders on this computer that the agent can search and read: papers, protocols, reports. Nothing leaves this computer. Cloud drives are not connected yet.")}
      </p>
      {access !== null && (
        <div className="mt-3">
          <Toggle
            checked={access}
            onChange={setAccessTo}
            label={t("Let the agent search and read my file libraries")}
            hint={t("Off: the agent does not see these folders at all, even when they are added below.")}
          />
        </div>
      )}
      {msg && <p className={`mt-2 text-sm ${msg.ok ? "text-accent" : "text-warn"}`}>{msg.text}</p>}
      <form
        className="mt-3 grid gap-2 sm:grid-cols-[1fr_12rem_auto]"
        onSubmit={(e) => {
          e.preventDefault();
          act(() => addLibrary(path.trim(), name.trim()), t("Added and indexed.")).then(() => {
            setPath("");
            setName("");
          });
        }}
      >
        <input className={inputCls} value={path} onChange={(e) => setPath(e.target.value)} placeholder={t("Full folder path, for example D:\\Papers")} aria-label={t("Folder path")} required />
        <input className={inputCls} value={name} onChange={(e) => setName(e.target.value)} placeholder={t("Name (optional)")} aria-label={t("Library name")} />
        <button type="submit" disabled={busy || !path.trim()} className="rounded-md bg-accent px-3 py-1.5 text-sm text-white disabled:opacity-40 dark:text-black">
          {t("Add folder")}
        </button>
      </form>
      <ul className="mt-3 divide-y divide-line text-sm">
        {libs?.map((l) => (
          <li key={l.id} className="flex flex-wrap items-center justify-between gap-2 py-2">
            <div className="min-w-0">
              <div className="font-medium">{l.name}</div>
              <div className="truncate font-mono text-xs text-soft">
                {l.path} · {t("{n} files", { n: l.files })}
                {l.indexed ? ` · ${t("indexed")} ${new Date(l.indexed * 1000).toLocaleString()}` : ""}
              </div>
            </div>
            <div className="flex gap-2">
              <button type="button" disabled={busy} onClick={() => act(() => reindexLibrary(l.id), t("Re-indexed."))} className="rounded-md border border-line px-2.5 py-1 hover:border-accent disabled:opacity-40">
                {t("Re-index")}
              </button>
              <button
                type="button"
                disabled={busy}
                onClick={() => {
                  if (window.confirm(t("Remove this library from the app? The folder itself is not changed."))) act(() => removeLibrary(l.id), t("Removed."));
                }}
                className="rounded-md px-2 py-1 text-soft hover:text-warn disabled:opacity-40"
              >
                {t("Remove")}
              </button>
            </div>
          </li>
        ))}
        {libs && libs.length === 0 && <li className="py-2 text-soft">{t("No library yet.")}</li>}
      </ul>
      <form
        className="mt-3 flex gap-2"
        onSubmit={(e) => {
          e.preventDefault();
          if (!q.trim()) return;
          searchLibraries(q.trim()).then((r) => setHits(r.results)).catch((err) => setMsg({ ok: false, text: String(err) }));
        }}
      >
        <input className={inputCls} value={q} onChange={(e) => setQ(e.target.value)} placeholder={t("Search the libraries, for example: tLNP stability")} aria-label={t("Search the libraries")} />
        <button type="submit" disabled={!q.trim()} className="rounded-md border border-line px-3 py-1.5 text-sm hover:border-accent disabled:opacity-40">
          {t("Search")}
        </button>
      </form>
      {hits && (
        <ul className="mt-3 space-y-2 text-sm">
          {hits.length === 0 && <li className="text-soft">{t("No file matches.")}</li>}
          {hits.map((h) => (
            <li key={`${h.library_id}-${h.path}`} className="rounded-md border border-line p-2">
              <div className="font-mono text-xs">
                [{h.library}] {h.path} <span className="text-soft">({h.kind})</span>
              </div>
              {h.snippet && <div className="mt-1 text-xs text-soft">…{h.snippet}…</div>}
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
