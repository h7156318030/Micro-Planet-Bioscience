"use client";

import { useEffect, useState } from "react";
import { getPaperSettings, importPapers, pullFromZotero, type ImportFormat, type ImportResult } from "@/lib/api";
import { useI18n } from "@/lib/i18n";
import { inputCls } from "@/components/settings/ui";

const FORMATS: { id: ImportFormat; label: string }[] = [
  { id: "auto", label: "Detect the format" },
  { id: "ris", label: "RIS (NoteExpress, Zotero, Mendeley, EndNote)" },
  { id: "bibtex", label: "BibTeX (.bib)" },
  { id: "endnote", label: "EndNote XML" },
  { id: "csljson", label: "CSL-JSON" },
];

function ResultList({ result }: { result: ImportResult }) {
  const { t } = useI18n();
  return (
    <div className="mt-3 space-y-1">
      <p>{t("{added} added, {existed} already in the library, {skipped} without a title.", { added: result.added, existed: result.existed, skipped: result.skipped })}</p>
      {result.pdfs && <p>{t("PDFs from Zotero: {saved} saved, {failed} could not be downloaded.", { saved: result.pdfs.saved, failed: result.pdfs.failed })}</p>}
      <ul className="max-h-40 space-y-0.5 overflow-y-auto text-xs text-soft">
        {result.results.slice(0, 100).map((r, i) => (
          <li key={i} className="truncate">
            {r.status === "added" ? "+ " : r.status === "existed" ? "= " : "× "}
            {r.title}
            {r.reason ? ` (${r.reason})` : ""}
          </li>
        ))}
      </ul>
    </div>
  );
}

/** Bring a library in from a file another reference manager exported (RIS, BibTeX, EndNote XML, CSL-JSON). A paper the library already has is linked, not saved twice. */
export function PaperImportCard({ onDone, projectId = "" }: { onDone: () => void; projectId?: string }) {
  const { t } = useI18n();
  const [format, setFormat] = useState<ImportFormat>("auto");
  const [text, setText] = useState("");
  const [fileName, setFileName] = useState("");
  const [busy, setBusy] = useState(false);
  const [dragging, setDragging] = useState(false);
  const [result, setResult] = useState<ImportResult | null>(null);
  const [error, setError] = useState<string | null>(null);

  const load = (file: File | undefined) => {
    if (!file) return;
    setFileName(file.name);
    setResult(null);
    setError(null);
    file.text().then(setText).catch(() => setError(t("The file could not be read.")));
  };

  const run = () => {
    setBusy(true);
    setError(null);
    setResult(null);
    importPapers(format, text, fileName.replace(/\.[^.]+$/, ""), projectId)
      .then((r) => {
        setResult(r);
        setText("");
        setFileName("");
        onDone();
      })
      .catch((e) => setError(e instanceof Error ? e.message : String(e)))
      .finally(() => setBusy(false));
  };

  return (
    <div className="text-sm">
      <label
        onDragOver={(e) => {
          e.preventDefault();
          setDragging(true);
        }}
        onDragLeave={() => setDragging(false)}
        onDrop={(e) => {
          e.preventDefault();
          setDragging(false);
          load(e.dataTransfer.files?.[0]);
        }}
        className={`flex cursor-pointer flex-col items-center gap-1 rounded-xl border border-dashed px-4 py-6 text-center ${dragging ? "border-accent bg-accent-soft" : "border-line hover:border-accent"}`}
      >
        <span className="font-medium">{fileName || t("Drop a file here, or choose one")}</span>
        <span className="text-xs text-soft">{t("RIS, BibTeX, EndNote XML or CSL-JSON, as exported by EndNote, NoteExpress, Zotero or Mendeley. The file stays on this computer.")}</span>
        <input type="file" accept=".ris,.bib,.bibtex,.xml,.json,.txt" className="hidden" onChange={(e) => load(e.target.files?.[0])} />
      </label>
      <div className="mt-3 flex flex-wrap items-center gap-2">
        <select className={`${inputCls} !w-auto`} value={format} onChange={(e) => setFormat(e.target.value as ImportFormat)} aria-label={t("Format")}>
          {FORMATS.map((f) => (
            <option key={f.id} value={f.id}>
              {t(f.label)}
            </option>
          ))}
        </select>
        <button type="button" disabled={busy || !text.trim()} onClick={run} className="rounded-md bg-accent px-3 py-1.5 text-white disabled:opacity-40 dark:text-black">
          {busy ? t("Importing…") : t("Import")}
        </button>
        <span className="text-xs text-soft">{t("Papers you already have are linked, not saved twice.")}</span>
      </div>
      {error && <p className="mt-2 text-warn">{error}</p>}
      {result && <ResultList result={result} />}
    </div>
  );
}

/** Pull the newest items of the user's own Zotero library into the paper library (the key and library id are in the paper settings). */
export function ZoteroPullCard({ onDone, onOpenSettings, projectId = "" }: { onDone: () => void; onOpenSettings: () => void; projectId?: string }) {
  const { t } = useI18n();
  const [ready, setReady] = useState<boolean | null>(null);
  const [limit, setLimit] = useState(200);
  const [withPdfs, setWithPdfs] = useState(false);
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState<ImportResult | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    getPaperSettings()
      .then((c) => setReady(Boolean(c.zotero.api_key_set && c.zotero.library_id)))
      .catch(() => setReady(false));
  }, []);

  const run = () => {
    setBusy(true);
    setError(null);
    setResult(null);
    pullFromZotero(limit, projectId, withPdfs)
      .then((r) => {
        setResult(r);
        onDone();
      })
      .catch((e) => setError(e instanceof Error ? e.message : String(e)))
      .finally(() => setBusy(false));
  };

  return (
    <div className="space-y-3 text-sm">
      <p className="text-xs text-soft">
        {t("Copies the newest items of your Zotero library here: title, authors, journal, abstract and tags. Items you already have are not saved twice.")}
      </p>
      {ready === false && (
        <p className="rounded-lg border border-line p-3">
          {t("Zotero is not set up yet. Enter your library id and API key in the paper settings first.")}{" "}
          <button type="button" onClick={onOpenSettings} className="text-accent hover:underline">
            {t("Open paper settings")}
          </button>
        </p>
      )}
      <div className="flex flex-wrap items-center gap-2">
        <label className="flex items-center gap-2 text-xs text-soft">
          {t("How many")}
          <select className={`${inputCls} !w-auto`} value={limit} onChange={(e) => setLimit(Number(e.target.value))}>
            {[50, 200, 500, 1000].map((n) => (
              <option key={n} value={n}>
                {n}
              </option>
            ))}
          </select>
        </label>
        <label className="flex items-center gap-1.5 text-xs text-soft" title={t("Only PDFs that Zotero itself stores can be downloaded; a file linked from your disk cannot.")}>
          <input type="checkbox" checked={withPdfs} onChange={(e) => setWithPdfs(e.target.checked)} />
          {t("Also download the PDFs stored in Zotero")}
        </label>
        <button type="button" disabled={busy || ready !== true} onClick={run} className="rounded-md bg-accent px-3 py-1.5 text-white disabled:opacity-40 dark:text-black">
          {busy ? t("Importing…") : t("Pull from Zotero")}
        </button>
      </div>
      {error && <p className="text-warn">{error}</p>}
      {result && <ResultList result={result} />}
    </div>
  );
}
