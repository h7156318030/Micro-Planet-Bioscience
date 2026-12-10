"use client";

import { useEffect, useState } from "react";
import { getPaperSettings, getPdfNaming, renamePdfs, savePaperSettings, scanPdfFolder, testZotero, type PaperSettings, type PdfNaming, type PdfScan } from "@/lib/api";
import { FolderField } from "@/components/library/folder-field";
import { useI18n } from "@/lib/i18n";
import { inputCls, cardBox } from "@/components/settings/ui";

/** The rule the PDF files are named by, the files that do not follow it yet (shown before anything is renamed), and the list kept beside them. */
function PdfNames({ onDone }: { onDone: () => void }) {
  const { t } = useI18n();
  const [info, setInfo] = useState<PdfNaming | null>(null);
  const [busy, setBusy] = useState(false);
  const [note, setNote] = useState("");
  const load = () => getPdfNaming().then(setInfo).catch((e) => setNote(e instanceof Error ? e.message : String(e)));
  useEffect(() => {
    void load();
  }, []);
  const rename = async () => {
    if (!info || !window.confirm(t("Rename {n} PDF files to the rule? The files are only renamed; nothing is deleted.", { n: info.renames.length }))) return;
    setBusy(true);
    try {
      const out = await renamePdfs();
      setNote(t("{n} files renamed.", { n: out.renamed.length }) + (out.failed.length ? ` ${t("{n} could not be renamed (open in another program?).", { n: out.failed.length })}` : ""));
      await load();
      onDone();
    } catch (e) {
      setNote(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  };
  return (
    <div className="space-y-2">
      <p className="font-medium">{t("PDF file names")}</p>
      <p className="text-xs text-soft">
        {t("First author_year_journal abbreviation_first words of the title_PubMed id (or DOI). A list of file names with their titles is kept in the PDF folder ({index}).", { index: info?.index ?? "…" })}
      </p>
      <p className="break-all font-mono text-xs">Jongh_2026_NatCommun_SLITRK2-knockdown-rescues-axonal_PMID43020779.pdf</p>
      {info && info.renames.length > 0 && (
        <>
          <ul className="max-h-40 space-y-1 overflow-y-auto text-xs">
            {info.renames.slice(0, 50).map((r) => (
              <li key={r.id} className="break-all">
                <span className="text-soft">{r.old}</span> → <span className="font-mono">{r.new}</span>
              </li>
            ))}
          </ul>
          <button type="button" disabled={busy} onClick={rename} className="rounded-md border border-line px-3 py-1.5 text-xs hover:border-accent disabled:opacity-40">
            {t("Rename these {n} files", { n: info.renames.length })}
          </button>
        </>
      )}
      {info && info.renames.length === 0 && <p className="text-xs text-soft">{t("Every PDF in the folder follows the rule.")}</p>}
      {note && <p role="status" className="text-xs text-accent">{note}</p>}
    </div>
  );
}

/** Settings of the paper library: the Unpaywall email, the Zotero library and key, and PaperQA2. */
export function PaperSettingsPanel({ onSaved }: { onSaved: () => void }) {
  const { t } = useI18n();
  const [cfg, setCfg] = useState<PaperSettings | null>(null);
  const [email, setEmail] = useState("");
  const [auto, setAuto] = useState(true);
  const [scanFolder, setScanFolder] = useState("");
  const [createFound, setCreateFound] = useState(false);
  const [scanning, setScanning] = useState(false);
  const [scan, setScan] = useState<PdfScan | null>(null);
  const [libId, setLibId] = useState("");
  const [libType, setLibType] = useState<"user" | "group">("user");
  const [key, setKey] = useState("");
  const [qOn, setQOn] = useState(false);
  const [qBase, setQBase] = useState("");
  const [qModel, setQModel] = useState("");
  const [qKey, setQKey] = useState("");
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);

  useEffect(() => {
    getPaperSettings()
      .then((c) => {
        setCfg(c);
        setEmail(c.unpaywall_email);
        setAuto(c.auto_fulltext);
        setLibId(c.zotero.library_id);
        setLibType(c.zotero.library_type);
        setQOn(c.paperqa.enabled);
        setQBase(c.paperqa.base_url);
        setQModel(c.paperqa.model);
      })
      .catch((e) => setMsg({ ok: false, text: e instanceof Error ? e.message : String(e) }));
  }, []);

  const save = () =>
    savePaperSettings({
      unpaywall_email: email,
      auto_fulltext: auto,
      zotero: { library_id: libId, library_type: libType, api_key: key },
      paperqa: { enabled: qOn, base_url: qBase, model: qModel, api_key: qKey },
    })
      .then((c) => {
        setCfg(c);
        setKey("");
        setQKey("");
        setMsg({ ok: true, text: t("Saved.") });
        onSaved();
      })
      .catch((e) => setMsg({ ok: false, text: e instanceof Error ? e.message : String(e) }));

  const test = () =>
    testZotero()
      .then(() => setMsg({ ok: true, text: t("Zotero accepted the key.") }))
      .catch((e) => setMsg({ ok: false, text: e instanceof Error ? e.message : String(e) }));

  if (!cfg) return <p className="mt-4 text-sm text-soft">{msg?.text ?? t("Loading…")}</p>;
  return (
    <section className={`mt-4 space-y-4 ${cardBox} text-sm`}>
      <div className="space-y-2">
        <p className="font-medium">{t("Full text")}</p>
        <label className="flex items-center gap-2">
          <input type="checkbox" checked={auto} onChange={(e) => setAuto(e.target.checked)} />
          <span>{t("Look for the full text of a paper as soon as it is saved")}</span>
        </label>
        <p className="text-xs text-soft">
          {t("Open-access copies only, from Europe PMC, OpenAlex, Semantic Scholar, Unpaywall, arXiv and bioRxiv. Only the paper's DOI or PubMed id is sent. A paper that is behind a paywall is not downloaded: open its page and attach the PDF yourself.")}
        </p>
        <p className="break-all text-xs text-soft">
          {t("PDF folder")}: <code className="rounded bg-codebg px-1">{cfg.pdf_dir}</code> · {t("It can be changed on the library home, under Paper PDFs.")}
        </p>
      </div>
      <PdfNames onDone={onSaved} />
      <div className="space-y-2">
        <p className="font-medium">{t("PDFs you already have")}</p>
        <p className="text-xs text-soft">{t("Choose a folder of PDFs: each is matched to its paper by the DOI it carries, its PubMed id or its title, and kept in the PDF folder. You can also drop PDFs onto the paper library.")}</p>
        <FolderField value={scanFolder} onChange={setScanFolder} placeholder={t("Choose a folder, or leave empty for the PDF folder")} ariaLabel={t("Folder of PDFs")} />
        <label className="flex items-center gap-2 text-xs">
          <input type="checkbox" checked={createFound} onChange={(e) => setCreateFound(e.target.checked)} />
          <span>{t("Also add the papers that a PDF with a DOI belongs to, when the library does not have them")}</span>
        </label>
        <button
          type="button"
          disabled={scanning}
          onClick={() => {
            setScanning(true);
            setScan(null);
            scanPdfFolder(scanFolder.trim(), createFound)
              .then((r) => {
                setScan(r);
                onSaved();
              })
              .catch((e) => setMsg({ ok: false, text: e instanceof Error ? e.message : String(e) }))
              .finally(() => setScanning(false));
          }}
          className="rounded-md border border-line px-3 py-1.5 hover:border-accent disabled:opacity-40"
        >
          {scanning ? t("Matching…") : t("Match the PDFs")}
        </button>
        {scan && (
          <div className="space-y-1 text-xs">
            <p className="text-accent">
              {t("{n} attached to their papers", { n: scan.matched.length })}
              {scan.created.length ? ` · ${t("{n} papers added", { n: scan.created.length })}` : ""}
              {scan.kept ? ` · ${t("{n} papers already had a PDF", { n: scan.kept })}` : ""}
              {scan.unmatched.length ? ` · ${t("{n} matched nothing", { n: scan.unmatched.length })}` : ""}
            </p>
            {scan.unmatched.length > 0 && (
              <ul className="max-h-32 overflow-y-auto text-soft">
                {scan.unmatched.slice(0, 30).map((u) => (
                  <li key={u.file} className="truncate" title={u.file}>
                    {u.name}
                    {u.doi ? ` · ${u.doi}` : ""}
                    {u.error ? ` · ${u.error}` : ""}
                  </li>
                ))}
              </ul>
            )}
          </div>
        )}
      </div>
      <div className="space-y-1">
        <label className="font-medium" htmlFor="unpaywall-email">{t("Email for Unpaywall")}</label>
        <p className="text-xs text-soft">
          {t("Unpaywall is one more source of open-access PDFs and asks for an email address. It is sent only to Unpaywall. Leave it empty to use the other sources only.")}
        </p>
        <input id="unpaywall-email" className={inputCls} value={email} onChange={(e) => setEmail(e.target.value)} placeholder="name@example.org" />
      </div>
      <div className="space-y-2">
        <p className="font-medium">{t("Zotero")}</p>
        <p className="text-xs text-soft">
          {t("Create an API key at zotero.org with write access to your library, then enter it here. The key is kept on this computer and is not shown again.")}
        </p>
        <div className="grid gap-2 sm:grid-cols-3">
          <input className={inputCls} value={libId} onChange={(e) => setLibId(e.target.value)} placeholder={t("Library id (a number)")} aria-label={t("Zotero library id")} />
          <select className={inputCls} value={libType} onChange={(e) => setLibType(e.target.value as "user" | "group")} aria-label={t("Library type")}>
            <option value="user">{t("My library")}</option>
            <option value="group">{t("Group library")}</option>
          </select>
          <input
            className={inputCls}
            type="password"
            value={key}
            onChange={(e) => setKey(e.target.value)}
            placeholder={cfg.zotero.api_key_set ? `${t("Key saved")} ${cfg.zotero.api_key_hint}` : t("API key")}
            aria-label={t("Zotero API key")}
          />
        </div>
      </div>
      <div className="space-y-2">
        <p className="font-medium">{t("PaperQA2: answers from the full text of your papers")}</p>
        <p className="text-xs text-soft">
          {t("When it is on, the agent can ask a question of the papers in your library (ask_papers). The text of the papers read for a question is sent to the model endpoint below, so only switch it on for papers you are willing to send to that endpoint.")}
        </p>
        <label className="flex items-center gap-2">
          <input type="checkbox" checked={qOn} onChange={(e) => setQOn(e.target.checked)} />
          <span>{t("Let the agent use PaperQA2")}</span>
        </label>
        <div className="grid gap-2 sm:grid-cols-3">
          <input className={inputCls} value={qBase} onChange={(e) => setQBase(e.target.value)} placeholder={t("Model endpoint, for example https://openrouter.ai/api/v1")} aria-label={t("Model endpoint")} />
          <input className={inputCls} value={qModel} onChange={(e) => setQModel(e.target.value)} placeholder={t("Model name, for example nvidia/nemotron-3-ultra-550b-a55b:free")} aria-label={t("Model name")} />
          <input className={inputCls} type="password" value={qKey} onChange={(e) => setQKey(e.target.value)} placeholder={cfg.paperqa.api_key_set ? `${t("Key saved")} ${cfg.paperqa.api_key_hint}` : t("API key for this endpoint")} aria-label={t("Endpoint API key")} />
        </div>
        <p className="text-xs text-soft">
          {cfg.paperqa.env_endpoint
            ? t("Left empty, the endpoint and key in the app's .env file (the OpenRouter settings) are used, and the model defaults to a free one.")
            : t("Left empty, a free model is used through the endpoint; add an endpoint and key first.")}
        </p>
      </div>
      <div className="flex flex-wrap items-center gap-2">
        <button type="button" onClick={save} className="rounded-md bg-accent px-3 py-1.5 text-white dark:text-black">{t("Save")}</button>
        <button type="button" onClick={test} disabled={!cfg.zotero.api_key_set} className="rounded-md border border-line px-3 py-1.5 disabled:opacity-40">
          {t("Test Zotero")}
        </button>
        {msg && <span className={msg.ok ? "text-accent" : "text-warn"}>{msg.text}</span>}
      </div>
    </section>
  );
}
