"use client";

import { useEffect, useState, type FormEvent } from "react";
import { getLibraryPaths, importFileToLibrary, saveUrlToLibrary, type SavedToLibrary } from "@/lib/api";
import { useI18n } from "@/lib/i18n";

const field = "rounded-lg border border-line bg-paper px-2.5 py-1.5 text-xs outline-none focus:border-accent";
const small = "rounded-md border border-line px-2.5 py-1 text-xs hover:border-accent disabled:opacity-40";

/** The library's categories, read once the form is shown. */
function useCategories() {
  const [list, setList] = useState<{ id: string; name: string }[]>([]);
  useEffect(() => {
    getLibraryPaths()
      .then((p) => setList(p.categories.map((c) => ({ id: c.id, name: c.name }))))
      .catch(() => {});
  }, []);
  return list;
}

function Categories({ value, onChange, auto }: { value: string; onChange: (v: string) => void; auto?: boolean }) {
  const { t } = useI18n();
  const list = useCategories();
  return (
    <select value={value} onChange={(e) => onChange(e.target.value)} aria-label={t("Library category")} className={field}>
      {auto && <option value="">{t("Category: by the site")}</option>}
      {list.map((c) => (
        <option key={c.id} value={c.id}>
          {t(c.name)}
        </option>
      ))}
    </select>
  );
}

/** What was saved, file by file. */
function Saved({ result }: { result: SavedToLibrary }) {
  const { t } = useI18n();
  return (
    <div role="status" className="space-y-1 text-xs">
      <p className={result.status === "link_only" ? "text-warn" : "text-accent"}>
        {result.status === "existing" ? t("This address is already in the library.") : result.status === "link_only" ? t("The page could not be read by the app, so only its address was kept. Open it in a browser and add the file to the library.") : t("Saved to the library: {n} files.", { n: result.files.length })}
      </p>
      <ul className="space-y-0.5 text-soft">
        {result.files.map((f) => (
          <li key={f.path} className="break-all" title={f.path}>
            {f.name}
          </li>
        ))}
      </ul>
      {result.status === "saved" && result.message.includes("Could not save") && <p className="text-warn">{result.message}</p>}
    </div>
  );
}

/** Save a web address (a page, a regulation, a PDF): an address can be given, or comes with the link the button stands beside. */
export function SaveUrlForm({ url: fixed, title = "", onDone }: { url?: string; title?: string; onDone?: () => void }) {
  const { t } = useI18n();
  const [url, setUrl] = useState(fixed ?? "");
  const [name, setName] = useState(title);
  const [category, setCategory] = useState("");
  const [attachments, setAttachments] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [result, setResult] = useState<SavedToLibrary | null>(null);

  const save = async (e: FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError("");
    setResult(null);
    try {
      setResult(await saveUrlToLibrary({ url: url.trim(), category, title: name.trim(), attachments }));
      onDone?.();
    } catch (x) {
      setError(x instanceof Error ? x.message : String(x));
    } finally {
      setBusy(false);
    }
  };

  return (
    <form onSubmit={save} className="space-y-2">
      <div className="flex flex-wrap items-center gap-2">
        {fixed === undefined && <input type="url" required value={url} onChange={(e) => setUrl(e.target.value)} placeholder="https://" aria-label={t("Address")} className={`${field} min-w-[16rem] flex-1`} />}
        <input value={name} onChange={(e) => setName(e.target.value)} placeholder={t("Title (optional: the page's own)")} aria-label={t("Title (optional: the page's own)")} className={`${field} min-w-[10rem] flex-1`} />
        <Categories value={category} onChange={setCategory} auto />
        <label className="flex items-center gap-1 text-xs">
          <input type="checkbox" checked={attachments} onChange={(e) => setAttachments(e.target.checked)} />
          {t("With attached files")}
        </label>
        <button type="submit" disabled={busy || !url.trim()} className={small}>
          {busy ? t("Saving…") : t("Save to library")}
        </button>
      </div>
      {error && <p className="text-xs text-warn">{error}</p>}
      {result && <Saved result={result} />}
    </form>
  );
}

/** A small "Save to library" beside a link; it opens the form under the link. */
export function SaveLinkButton({ url, title, className = "ml-2 whitespace-nowrap text-xs text-soft underline-offset-2 hover:text-accent hover:underline" }: { url: string; title?: string; className?: string }) {
  const { t } = useI18n();
  const [open, setOpen] = useState(false);
  if (!/^https?:\/\//i.test(url)) return null;
  return (
    <>
      <button type="button" aria-expanded={open} onClick={() => setOpen((v) => !v)} className={className}>
        {t("Save to library")}
      </button>
      {open && (
        <span className="mt-1 block rounded-lg border border-line bg-card p-2">
          <SaveUrlForm url={url} title={title} />
        </span>
      )}
    </>
  );
}

/** Copy a result file into a category of the library. */
export function SaveFileButton({ path }: { path: string }) {
  const { t } = useI18n();
  const [open, setOpen] = useState(false);
  const [category, setCategory] = useState("other");
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const save = async () => {
    setBusy(true);
    setNote("");
    try {
      const out = await importFileToLibrary(category, path);
      setNote(out.existing ? t("That file is already in the library.") : `${t("Added to the library")}: ${out.path}`);
    } catch (e) {
      setNote(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  };
  return (
    <>
      <button type="button" aria-expanded={open} onClick={() => setOpen((v) => !v)} className="text-xs text-accent underline-offset-2 hover:underline">
        {t("Save to library")}
      </button>
      {open && (
        <span className="flex w-full flex-wrap items-center gap-2">
          <Categories value={category} onChange={setCategory} />
          <button type="button" disabled={busy} onClick={save} className={small}>
            {busy ? t("Saving…") : t("Save")}
          </button>
          {note && <span role="status" className="break-all text-xs text-soft">{note}</span>}
        </span>
      )}
    </>
  );
}
