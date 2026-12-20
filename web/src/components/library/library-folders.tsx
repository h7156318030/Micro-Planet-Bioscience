"use client";

import { useEffect, useState } from "react";
import { getLibraryPaths, putLibraryPaths, type LibraryPaths } from "@/lib/api";
import { categoryLabel } from "@/components/library/category-panel";
import { alertError, btnSmall } from "@/components/settings/ui";
import { FolderField } from "@/components/library/folder-field";
import { useI18n } from "@/lib/i18n";

/** Where the library lives on this computer: the main library folder, and the folder of each sub-library (where the files imported into it are copied). The agent is told these
 *  folders, so it can say where a file went; when a file should go somewhere else, the person says so in the chat and the agent names that folder for that file. */
export function LibraryFolders({ onSaved }: { onSaved?: () => void } = {}) {
  const { t } = useI18n();
  const [info, setInfo] = useState<LibraryPaths | null>(null);
  const [draft, setDraft] = useState<Record<string, string>>({}); // what is typed, by "root" or category id (absent: unchanged)
  const [note, setNote] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const apply = (r: LibraryPaths) => {
    setInfo(r);
    setDraft({});
  };
  useEffect(() => {
    getLibraryPaths()
      .then(apply)
      .catch((e) => setError(e instanceof Error ? e.message : String(e)));
  }, []);

  const save = (body: { root?: string; category?: string; extra?: "sites" | "research_templates" | "paper_pdfs"; path?: string }, done: string) => {
    setBusy(true);
    setError(null);
    setNote(null);
    putLibraryPaths(body as Parameters<typeof putLibraryPaths>[0])
      .then((r) => {
        apply(r);
        setNote(done);
        onSaved?.();
      })
      .catch((e) => setError(e instanceof Error ? e.message : String(e)))
      .finally(() => setBusy(false));
  };

  if (!info) return error ? <div className={alertError}>{error}</div> : null;
  const rootValue = draft.root ?? info.root;
  return (
    <section className="rounded-2xl border border-line bg-card p-5">
      <h2 className="font-serif text-lg font-semibold">{t("Library folders")}</h2>
      <p className="mt-0.5 text-sm text-soft">
        {t("Where the library keeps its files on this computer. The agent is told these folders. For a file that belongs elsewhere, say which folder in the chat, or choose it here.")}
      </p>
      {error && <div className={`${alertError} mt-3`}>{error}</div>}
      {note && <p className="mt-3 text-xs text-accent">{note}</p>}

      <div className="mt-4">
        <label className="block text-sm font-medium" htmlFor="library-root">
          {t("Main library folder")}
        </label>
        <div className="mt-1 flex flex-wrap items-center gap-2">
          <FolderField id="library-root" value={rootValue} onChange={(v) => setDraft((d) => ({ ...d, root: v }))} className="w-full sm:w-auto sm:flex-1" />
          <button type="button" className={btnSmall} disabled={busy || rootValue === info.root} onClick={() => save({ root: rootValue }, t("The main library folder is saved. New sub-library folders are made under it."))}>
            {t("Save")}
          </button>
          <button type="button" className={btnSmall} disabled={busy || info.root === info.default_root} onClick={() => save({ root: "" }, t("Back to the default folder."))}>
            {t("Use the default")}
          </button>
        </div>
        <p className="mt-1 text-xs text-soft">{t("Sub-libraries that have no folder of their own get one under this folder.")}</p>
      </div>

      <ul className="mt-4 space-y-3">
        {info.categories.map((c) => {
          const value = draft[c.id] ?? c.path;
          return (
            <li key={c.id}>
              <label className="block text-sm font-medium" htmlFor={`library-folder-${c.id}`}>
                {categoryLabel({ id: c.id, name: c.name, builtin: c.builtin, folders: 0 }, t)}
                {c.custom && <span className="ml-2 rounded bg-codebg px-1.5 py-px text-[11px] font-normal text-soft">{t("Chosen by you")}</span>}
              </label>
              <div className="mt-1 flex flex-wrap items-center gap-2">
                <FolderField id={`library-folder-${c.id}`} value={value} onChange={(v) => setDraft((d) => ({ ...d, [c.id]: v }))} className="w-full sm:w-auto sm:flex-1" />
                <button type="button" className={btnSmall} disabled={busy || value === c.path} onClick={() => save({ category: c.id, path: value }, t("The folder is saved."))}>
                  {t("Save")}
                </button>
                <button type="button" className={btnSmall} disabled={busy || !c.custom} onClick={() => save({ category: c.id, path: "" }, t("Back to the default folder."))}>
                  {t("Use the default")}
                </button>
              </div>
            </li>
          );
        })}
        {info.extras.map((c) => {
          const value = draft[c.id] ?? c.path;
          return (
            <li key={c.id}>
              <label className="block text-sm font-medium" htmlFor={`library-folder-${c.id}`}>
                {t(c.name)}
                {c.custom && <span className="ml-2 rounded bg-codebg px-1.5 py-px text-[11px] font-normal text-soft">{t("Chosen by you")}</span>}
              </label>
              <div className="mt-1 flex flex-wrap items-center gap-2">
                <FolderField id={`library-folder-${c.id}`} value={value} onChange={(v) => setDraft((d) => ({ ...d, [c.id]: v }))} className="w-full sm:w-auto sm:flex-1" />
                <button type="button" className={btnSmall} disabled={busy || value === c.path} onClick={() => save({ extra: c.id, path: value }, t("The folder is saved."))}>
                  {t("Save")}
                </button>
                <button type="button" className={btnSmall} disabled={busy || !c.custom} onClick={() => save({ extra: c.id, path: "" }, t("Back to the default folder."))}>
                  {t("Use the default")}
                </button>
              </div>
              <p className="mt-1 text-xs text-soft">
                {(c.id as string) === "sites"
                  ? t("The websites are kept in the app; a copy is written to this folder (sites.json and sites.md) for backup or sharing.")
                  : (c.id as string) === "research_templates"
                    ? t("Your own research templates are kept in this folder (research-templates.json). Changing the folder copies them to the new one.")
                    : (c.id as string) === "paper_pdfs"
                      ? t("Downloaded paper PDFs are kept in this folder. Changing the folder copies existing PDFs to the new one.")
                      : ""}
              </p>
            </li>
          );
        })}
      </ul>
    </section>
  );
}
