"use client";

import { useEffect, useMemo, useState } from "react";
import { CitationGraphPanel } from "@/components/library/citation-graph-panel";
import { PaperCardPanel } from "@/components/library/paper-card-panel";
import { PaperStructurePanel } from "@/components/library/paper-structure-panel";
import { DOC_TYPES, attachPaperPdfUrl, getPaperSettings, paperPdfUrl, paperTextUrl, type PaperFields, type PaperPatch, type PaperStatus, type SavedPaper } from "@/lib/api";
import { DATA_FORMATS, StyleSearch, citations, copyReferences, shortTitle, useCiteStyle, useCslStyles } from "@/components/library/cite-styles";
import { authorLines, guessedNames } from "@/lib/authors";
import { useI18n } from "@/lib/i18n";
import { inputCls } from "@/components/settings/ui";
import { Expandable } from "@/components/ui/expandable";
import { PdfPane } from "@/components/results/pdf-review";

export const STATUS_LABEL: Record<PaperStatus, string> = { to_read: "To read", reading: "Reading", done: "Done" };
const SOURCE_LABEL: Record<string, string> = { europepmc: "Europe PMC", pubmedcentral: "PubMed Central", openalex: "OpenAlex", semanticscholar: "Semantic Scholar", unpaywall: "Unpaywall", arxiv: "arXiv", biorxiv: "bioRxiv", medrxiv: "medRxiv", upload: "uploaded", link: "from a link", folder: "from a folder" };

/** Five stars; a click sets the rating, a click on the current rating clears it. */
export function Stars({ value, onChange, size = "text-base" }: { value: number; onChange?: (n: number) => void; size?: string }) {
  const { t } = useI18n();
  return (
    <span role={onChange ? "radiogroup" : "img"} aria-label={t("Rating: {n} of 5", { n: value })} className={`inline-flex ${size} leading-none`}>
      {[1, 2, 3, 4, 5].map((n) => {
        const on = n <= value;
        return onChange ? (
          <button
            key={n}
            type="button"
            role="radio"
            aria-checked={value === n}
            aria-label={t("{n} stars", { n })}
            onClick={() => onChange(value === n ? 0 : n)}
            className={`px-px ${on ? "text-amber-500" : "text-line hover:text-amber-400"}`}
          >
            ★
          </button>
        ) : (
          <span key={n} aria-hidden="true" className={`px-px ${on ? "text-amber-500" : "text-line"}`}>
            ★
          </span>
        );
      })}
    </span>
  );
}

type Tab = "info" | "notes" | "fulltext" | "cite" | "related";
const TABS: { id: Tab; label: string }[] = [
  { id: "info", label: "Details" },
  { id: "notes", label: "Notes" },
  { id: "fulltext", label: "Full text" },
  { id: "cite", label: "Cite" },
  { id: "related", label: "Related" },
];

const FIELD_LABELS: { key: keyof PaperFields; label: string; area?: boolean; narrow?: boolean }[] = [
  { key: "title", label: "Title", area: true },
  { key: "authors", label: "Authors: one per line, as Family, Given", area: true },
  { key: "journal", label: "Journal" },
  { key: "publisher", label: "Publisher" },
  { key: "year", label: "Year", narrow: true },
  { key: "volume", label: "Volume", narrow: true },
  { key: "issue", label: "Issue", narrow: true },
  { key: "pages", label: "Pages", narrow: true },
  { key: "doi", label: "DOI" },
];

type Handlers = {
  onChange: (id: string, patch: PaperPatch) => Promise<void> | void;
  onRemove: (id: string) => void;
  onFetchPdf: (id: string) => void;
  onUploadPdf: (id: string, file: File | undefined) => void;
  onPushZotero: (id: string) => void;
  onCheckRetraction: (id: string) => void;
  onFillDetails: (id: string) => void;
  onVerifyAuthors: (id: string) => void;
  onUnlinkHere: (id: string) => void;
  onLinkHere: (id: string) => void;
  onChanged: () => void;
  onNotice: (ok: boolean, text: string) => void;
};

/** The right-hand pane of the library: everything about one paper, as EndNote's reference pane. Fields are edited in place and saved with Save. */
export function PaperDetail({ paper, inScope, busy, onClose, ...h }: { paper: SavedPaper; inScope: boolean; busy: boolean; onClose: () => void } & Handlers) {
  const { t } = useI18n();
  const [tab, setTab] = useState<Tab>("info");
  const [reading, setReading] = useState(false); // the PDF is open in the reader of the full-text tab
  // A change that fails is reported in the notice line; the fields form below reports its own errors.
  const quiet = (id: string, patch: PaperPatch) =>
    Promise.resolve(h.onChange(id, patch)).catch((e) => h.onNotice(false, e instanceof Error ? e.message : String(e)));

  return (
    <aside aria-label={t("Paper details")} className="flex min-h-0 flex-col border-line bg-panel lg:w-[26rem] lg:shrink-0 lg:border-l">
      <header className="border-b border-line px-4 pb-3 pt-3">
        <div className="flex items-start gap-2">
          <h2 className="line-clamp-3 min-w-0 flex-1 font-serif text-lg font-semibold leading-snug">{paper.title || paper.url}</h2>
          <button type="button" onClick={onClose} aria-label={t("Close the details")} title={t("Close the details")} className="grid size-7 shrink-0 place-items-center rounded-md text-soft hover:bg-card hover:text-ink">
            ✕
          </button>
        </div>
        <div className="mt-2 flex flex-wrap items-center gap-x-3 gap-y-2">
          <Stars value={paper.rating} onChange={(n) => quiet(paper.id, { rating: n })} size="text-xl" />
          <div className="flex gap-1" role="radiogroup" aria-label={t("Reading status")}>
            {(Object.keys(STATUS_LABEL) as PaperStatus[]).map((st) => (
              <button
                key={st}
                type="button"
                role="radio"
                aria-checked={paper.status === st}
                onClick={() => paper.status !== st && quiet(paper.id, { status: st })}
                className={`rounded-full border px-2.5 py-0.5 text-xs ${paper.status === st ? "border-accent bg-accent-soft text-accent" : "border-line text-soft hover:border-accent"}`}
              >
                {t(STATUS_LABEL[st])}
              </button>
            ))}
          </div>
        </div>
        <div className="mt-2 flex flex-wrap items-center gap-2 text-xs">
          {paper.has_pdf && (
            <button
              type="button"
              onClick={() => {
                setTab("fulltext");
                setReading(true);
              }}
              className="rounded-md bg-accent px-2.5 py-1 text-white dark:text-black"
            >
              {t("Read the PDF")}
            </button>
          )}
          {paper.url && (
            <a href={paper.url} target="_blank" rel="noreferrer" className="rounded-md border border-line px-2.5 py-1 hover:border-accent">
              {t("Open the page")}
            </a>
          )}
          {paper.zotero_key && <span className="rounded-full border border-line px-2 py-px text-soft">Zotero</span>}
          <button type="button" onClick={() => h.onRemove(paper.id)} className="ml-auto text-soft hover:text-warn">
            {t("Remove")}
          </button>
        </div>
      </header>

      {paper.retraction && <RetractionBanner paper={paper} />}

      <div role="tablist" aria-label={t("Paper details")} className="flex gap-1 overflow-x-auto border-b border-line px-3 pt-1">
        {TABS.map((x) => (
          <button
            key={x.id}
            type="button"
            role="tab"
            aria-selected={tab === x.id}
            onClick={() => setTab(x.id)}
            className={`-mb-px whitespace-nowrap border-b-2 px-2.5 py-2 text-sm ${tab === x.id ? "border-accent font-medium text-ink" : "border-transparent text-soft hover:text-ink"}`}
          >
            {t(x.label)}
          </button>
        ))}
      </div>

      <div className="min-h-0 flex-1 overflow-y-auto px-4 py-3 text-sm">
        {tab === "info" && <InfoTab paper={paper} busy={busy} onSave={(fields) => h.onChange(paper.id, { fields })} onCheckRetraction={() => h.onCheckRetraction(paper.id)} onFillDetails={() => h.onFillDetails(paper.id)} onVerifyAuthors={() => h.onVerifyAuthors(paper.id)} />}
        {tab === "notes" && <NotesTab paper={paper} inScope={inScope} onChange={quiet} onUnlinkHere={h.onUnlinkHere} onLinkHere={h.onLinkHere} />}
        {tab === "fulltext" && <FullTextTab paper={paper} busy={busy} h={h} reading={reading} setReading={setReading} />}
        {tab === "cite" && <CiteTab paper={paper} onNotice={h.onNotice} />}
        {tab === "related" && (
          <div className="space-y-4">
            {paper.doi || paper.url ? <CitationGraphPanel identifier={paper.doi || paper.url} /> : <p className="text-soft">{t("This paper has no DOI or link to look up.")}</p>}
            <PaperCardPanel paper={paper} onChanged={h.onChanged} />
          </div>
        )}
      </div>
    </aside>
  );
}

const RETRACTION_TEXT = {
  retracted: "This paper was retracted. Do not cite it as sound evidence.",
  concern: "The publisher has put an expression of concern on this paper.",
  corrected: "A correction was published for this paper. Check the notice before you cite it.",
} as const;

/** Shown above the tabs when the retraction check found a notice: the reader sees it before anything else about the paper. */
function RetractionBanner({ paper }: { paper: SavedPaper }) {
  const { t } = useI18n();
  const r = paper.retraction;
  if (!r) return null;
  const bad = r.state === "retracted";
  return (
    <div role="alert" className={`border-b px-4 py-2.5 text-xs ${bad ? "border-warn/50 bg-warn/10" : "border-amber-500/50 bg-amber-500/10"}`}>
      <p className="font-medium">{(bad ? "⚠ " : "") + t(RETRACTION_TEXT[r.state])}</p>
      <p className="mt-1 text-soft">
        {r.notices.map((n, i) => (
          <span key={i}>
            {i > 0 && " · "}
            <a href={`https://doi.org/${n.doi}`} target="_blank" rel="noreferrer" className="text-accent hover:underline">
              {t(n.type.replace(/_/g, " "))} {n.doi}
            </a>
          </span>
        ))}
      </p>
    </div>
  );
}

function InfoTab({
  paper,
  busy,
  onSave,
  onCheckRetraction,
  onFillDetails,
  onVerifyAuthors,
}: {
  paper: SavedPaper;
  busy: boolean;
  onSave: (fields: PaperFields) => Promise<void> | void;
  onCheckRetraction: () => void;
  onFillDetails: () => void;
  onVerifyAuthors: () => void;
}) {
  const { t } = useI18n();
  const initial = useMemo<Record<keyof PaperFields, string>>(
    () => ({
      title: paper.title, authors: authorLines(paper.author_list), journal: paper.journal, year: paper.year, volume: paper.volume, issue: paper.issue, pages: paper.pages, doi: paper.doi, abstract: paper.abstract,
      publisher: paper.publisher, doc_type: paper.doc_type,
    }),
    [paper],
  );
  const sig = JSON.stringify(initial);
  const [draft, setDraft] = useState(initial);
  const [seen, setSeen] = useState(sig);
  const [error, setError] = useState<string | null>(null);
  if (seen !== sig) {
    // The paper was saved or reloaded: show what is stored now (an edit in progress is kept while the stored values stay the same).
    setSeen(sig);
    setDraft(initial);
  }

  const changed = (Object.keys(initial) as (keyof PaperFields)[]).filter((k) => draft[k] !== initial[k]);
  const save = async () => {
    setError(null);
    const fields: PaperFields = {};
    for (const k of changed) fields[k] = draft[k];
    try {
      await onSave(fields);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    }
  };
  const set = (k: keyof PaperFields, v: string) => setDraft((d) => ({ ...d, [k]: v }));

  return (
    <div className="space-y-3">
      <div className="grid grid-cols-4 gap-2">
        <label className="col-span-4 block text-xs text-soft">
          {t("Type")}
          <select className={`${inputCls} mt-1 text-ink`} value={draft.doc_type} onChange={(e) => set("doc_type", e.target.value)}>
            {DOC_TYPES.map((d) => (
              <option key={d.id} value={d.id}>
                {t(d.label)}
              </option>
            ))}
          </select>
        </label>
        {FIELD_LABELS.map((f) => (
          <label key={f.key} className={`block text-xs text-soft ${f.narrow ? "col-span-1" : "col-span-4"}`}>
            {f.key === "journal" ? t(DOC_TYPES.find((d) => d.id === draft.doc_type)?.container ?? "Journal") : t(f.label)}
            {f.area ? (
              <textarea className={`${inputCls} mt-1 min-h-[2.5rem] text-ink`} rows={f.key === "title" ? 2 : 2} value={draft[f.key]} onChange={(e) => set(f.key, e.target.value)} />
            ) : (
              <input className={`${inputCls} mt-1 text-ink`} value={draft[f.key]} onChange={(e) => set(f.key, e.target.value)} inputMode={f.key === "year" ? "numeric" : undefined} />
            )}
          </label>
        ))}
      </div>
      {paper.authors_unsure > 0 && (
        <div className="rounded-lg border border-amber-500/50 bg-amber-500/10 p-2.5 text-xs">
          <p className="font-medium">{t("{n} author names were split from text and may be wrong", { n: paper.authors_unsure })}</p>
          <p className="mt-1 text-soft">{guessedNames(paper.author_list).slice(0, 6).join(" · ")}{paper.authors_unsure > 6 ? " …" : ""}</p>
          <p className="mt-1 text-soft">{t("Write each as Family, Given (a particle goes before the family name: van den Bovenkamp, M), then press Confirm names.")}</p>
          <div className="mt-2 flex flex-wrap gap-2">
            <button type="button" onClick={() => onSave({ authors: draft.authors })} className="rounded-md border border-line px-2 py-1 hover:border-accent">
              {t("Confirm names")}
            </button>
            {(paper.doi || paper.key.startsWith("pmid:")) && (
              <button type="button" disabled={busy} onClick={onVerifyAuthors} className="rounded-md border border-line px-2 py-1 hover:border-accent disabled:opacity-40">
                {t("Check against Crossref or PubMed")}
              </button>
            )}
          </div>
        </div>
      )}
      <label className="block text-xs text-soft">
        {t("Abstract")}
        <textarea className={`${inputCls} mt-1 min-h-[8rem] text-ink`} rows={8} value={draft.abstract} onChange={(e) => set("abstract", e.target.value)} placeholder={t("No abstract saved. Paste it here, or import a file that has it.")} />
      </label>
      {(!paper.abstract || !paper.volume || !paper.pages) && (paper.doi || paper.key.startsWith("pmid:")) && (
        <button type="button" disabled={busy} onClick={onFillDetails} className="rounded-md border border-line px-2.5 py-1 text-xs hover:border-accent disabled:opacity-40">
          {t("Fill in the missing details from the DOI or PMID")}
        </button>
      )}
      <div className="flex flex-wrap items-center gap-2">
        <button type="button" disabled={changed.length === 0} onClick={save} className="rounded-md bg-accent px-3 py-1.5 text-white disabled:opacity-40 dark:text-black">
          {t("Save")}
        </button>
        <button type="button" disabled={changed.length === 0} onClick={() => setDraft(initial)} className="rounded-md border border-line px-3 py-1.5 hover:border-accent disabled:opacity-40">
          {t("Revert")}
        </button>
        {error && <span className="text-warn">{error}</span>}
      </div>
      <div className="flex flex-wrap items-center gap-2 border-t border-line pt-3 text-xs text-soft">
        <button type="button" disabled={busy || !paper.doi} onClick={onCheckRetraction} className="rounded-md border border-line px-2.5 py-1 text-ink hover:border-accent disabled:opacity-40" title={paper.doi ? undefined : t("This paper has no DOI to check.")}>
          {t("Check for retraction")}
        </button>
        <span>
          {paper.retraction_checked ? t("Checked {date}", { date: new Date(paper.retraction_checked * 1000).toLocaleDateString() }) : t("Not checked yet")}
          {" · "}
          {t("Added {date}", { date: new Date(paper.added * 1000).toLocaleDateString() })}
        </span>
      </div>
    </div>
  );
}

function NotesTab({
  paper,
  inScope,
  onChange,
  onUnlinkHere,
  onLinkHere,
}: {
  paper: SavedPaper;
  inScope: boolean;
  onChange: (id: string, patch: PaperPatch) => unknown;
  onUnlinkHere: (id: string) => void;
  onLinkHere: (id: string) => void;
}) {
  const { t } = useI18n();
  const storedTags = paper.tags.join(", ");
  const [tags, setTags] = useState(storedTags);
  const [note, setNote] = useState(paper.note);
  const [seen, setSeen] = useState({ tags: storedTags, note: paper.note });
  if (seen.tags !== storedTags || seen.note !== paper.note) {
    setSeen({ tags: storedTags, note: paper.note });
    setTags(storedTags);
    setNote(paper.note);
  }
  return (
    <div className="space-y-3">
      <label className="block text-xs text-soft">
        {t("Tags")}
        <input
          className={`${inputCls} mt-1 text-ink`}
          value={tags}
          onChange={(e) => setTags(e.target.value)}
          onBlur={() => tags !== paper.tags.join(", ") && onChange(paper.id, { tags })}
          placeholder={t("Tags, separated by commas")}
        />
      </label>
      <label className="block text-xs text-soft">
        {t("Note")}
        <textarea
          className={`${inputCls} mt-1 min-h-[10rem] text-ink`}
          rows={9}
          value={note}
          onChange={(e) => setNote(e.target.value)}
          onBlur={() => note !== paper.note && onChange(paper.id, { note })}
          placeholder={t("Your note on this paper")}
        />
      </label>
      <p className="text-xs text-soft">{t("Tags and the note are saved when you leave the box. The agent can search both.")}</p>
      {inScope && (
        <div className="flex gap-3 text-xs">
          <button type="button" onClick={() => onLinkHere(paper.id)} className="text-soft hover:text-accent">
            {t("Also add here")}
          </button>
          <button type="button" onClick={() => onUnlinkHere(paper.id)} className="text-soft hover:text-warn">
            {t("Remove from here")}
          </button>
        </div>
      )}
    </div>
  );
}

/** Where the paper's own page is, for downloading by hand: the address kept from the last lookup, else its DOI or link. */
function paperPage(paper: SavedPaper): string {
  return paper.ft_landing || (paper.doi ? `https://doi.org/${paper.doi}` : paper.url);
}

function FullTextTab({ paper, busy, h, reading, setReading }: { paper: SavedPaper; busy: boolean; h: Handlers; reading: boolean; setReading: (v: boolean) => void }) {
  const { t } = useI18n();
  const [link, setLink] = useState("");
  const [folder, setFolder] = useState("");
  useEffect(() => {
    getPaperSettings().then((c) => setFolder(c.pdf_dir)).catch(() => undefined);
  }, []);
  const page = paperPage(paper);
  return (
    <div className="space-y-3">
      {paper.has_pdf ? (
        <div className="space-y-2">
          <p className="flex flex-wrap items-center gap-3">
            <button type="button" onClick={() => setReading(!reading)} aria-expanded={reading} className="rounded-md border border-line px-2.5 py-1 text-sm hover:border-accent">
              {reading ? t("Hide the reader") : t("Read here")}
            </button>
            <a href={paperPdfUrl(paper.id)} target="_blank" rel="noreferrer" className="text-accent hover:underline">
              {t("Open in a new tab")}
            </a>
            <a href={paperPdfUrl(paper.id, true)} className="text-accent hover:underline">
              {t("Download")}
            </a>
            <span className="text-xs text-soft">{paper.pdf_source ? t(SOURCE_LABEL[paper.pdf_source] ?? paper.pdf_source) : ""}</span>
          </p>
          {paper.pdf_path && (
            <p className="break-all text-xs text-soft">
              {t("File name")}: <span className="font-mono">{paper.pdf_path.split(/[\\/]/).pop()}</span>
            </p>
          )}
          {reading && (
            <Expandable label={paper.title} className="h-[78vh]">
              {() => <PdfPane source={{ paper: paper.id }} viewerUrl={paperPdfUrl(paper.id)} title={paper.title} fill />}
            </Expandable>
          )}
        </div>
      ) : paper.has_text ? (
        <p>
          <a href={paperTextUrl(paper.id)} target="_blank" rel="noreferrer" className="text-accent hover:underline">
            {t("Open article text")}
          </a>{" "}
          <span className="text-xs text-soft">{t("PubMed Central")}</span>
        </p>
      ) : (
        <div className="flex flex-wrap items-center gap-2">
          <button type="button" disabled={busy} onClick={() => h.onFetchPdf(paper.id)} className="rounded-md border border-line px-2.5 py-1 hover:border-accent disabled:opacity-40">
            {t("Find full text")}
          </button>
          <label className="cursor-pointer rounded-md border border-line px-2.5 py-1 hover:border-accent">
            {t("Upload PDF")}
            <input type="file" accept="application/pdf" className="hidden" disabled={busy} onChange={(e) => h.onUploadPdf(paper.id, e.target.files?.[0])} />
          </label>
        </div>
      )}
      {!paper.has_pdf && paper.pdf_note && <p className="text-xs text-soft">{paper.pdf_note}</p>}
      {paper.has_pdf && paper.pdf_path && (
        <p className="break-all text-xs text-soft" title={t("The PDF folder can be changed on the library home")}>
          {t("Saved as")} {folder ? `${folder}\\` : ""}
          {paper.pdf_path}
        </p>
      )}
      {!paper.has_pdf && (
        <div className="space-y-2 rounded-lg border border-line p-2.5 text-xs">
          <p className="text-soft">{t("Not open access? Open the paper's page, download the PDF there, then attach it: choose the file, paste its address, or drop it onto the paper library.")}</p>
          <div className="flex flex-wrap items-center gap-2">
            {page && (
              <a href={page} target="_blank" rel="noreferrer" className="rounded-md border border-line px-2.5 py-1 text-sm hover:border-accent">
                {t("Open the paper's page")} ↗
              </a>
            )}
            <input
              value={link}
              onChange={(e) => setLink(e.target.value)}
              placeholder={t("Paste the PDF's address")}
              aria-label={t("Address of the PDF")}
              className="min-w-0 flex-1 rounded-md border border-line bg-paper px-2 py-1 text-xs outline-none focus:border-accent"
            />
            <button
              type="button"
              disabled={busy || !/^https?:\/\//.test(link.trim())}
              onClick={() =>
                attachPaperPdfUrl(paper.id, link.trim())
                  .then(() => {
                    setLink("");
                    h.onNotice(true, t("PDF saved."));
                    h.onChanged();
                  })
                  .catch((e) => h.onNotice(false, e instanceof Error ? e.message : String(e)))
              }
              className="rounded-md border border-line px-2.5 py-1 text-sm hover:border-accent disabled:opacity-40"
            >
              {t("Download")}
            </button>
          </div>
        </div>
      )}
      {paper.has_pdf && (
        <label className="inline-block cursor-pointer text-xs text-soft hover:text-accent">
          {t("Replace the PDF")}
          <input type="file" accept="application/pdf" className="hidden" disabled={busy} onChange={(e) => h.onUploadPdf(paper.id, e.target.files?.[0])} />
        </label>
      )}
      {!paper.zotero_key && (
        <button type="button" disabled={busy} onClick={() => h.onPushZotero(paper.id)} className="block rounded-md border border-line px-2.5 py-1 text-xs hover:border-accent disabled:opacity-40">
          {t("Push to Zotero")}
        </button>
      )}
      {paper.has_pdf && <PaperStructurePanel paperId={paper.id} />}
    </div>
  );
}

function CiteTab({ paper, onNotice }: { paper: SavedPaper; onNotice: (ok: boolean, text: string) => void }) {
  const { t } = useI18n();
  const { styles, engine, common, reload } = useCslStyles();
  const [style, setStyle] = useCiteStyle();
  const [more, setMore] = useState(false);
  const [text, setText] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  // The text depends on the paper as saved: editing a field changes it, so it is read again then.
  const stamp = `${paper.id}:${paper.updated}`;
  const ready = styles !== null;

  useEffect(() => {
    if (!ready) return;
    let live = true;
    citations([paper.id], style, engine)
      .then((x) => live && (setText(x.text), setError(null)))
      .catch((e) => live && (setText(null), setError(e instanceof Error ? e.message : String(e))));
    return () => {
      live = false;
    };
  }, [style, paper.id, stamp, engine, ready]);

  const copy = () =>
    copyReferences([paper.id], style, engine)
      .then(() => onNotice(true, t("Citation copied.")))
      .catch(() => onNotice(false, t("The browser did not allow copying. Select the text and copy it.")));

  const chips = [...common.map((s) => ({ id: s.id, label: shortTitle(s) })), ...DATA_FORMATS.map((f) => ({ id: f.id as string, label: f.label }))];
  const known = chips.some((c) => c.id === style);

  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center gap-1" role="radiogroup" aria-label={t("Citation style")}>
        {chips.map((s) => (
          <button
            key={s.id}
            type="button"
            role="radio"
            aria-checked={style === s.id}
            onClick={() => setStyle(s.id)}
            className={`rounded-full border px-2.5 py-0.5 text-xs ${style === s.id ? "border-accent bg-accent-soft text-accent" : "border-line text-soft hover:border-accent"}`}
          >
            {s.label}
          </button>
        ))}
        {!known && (
          <span role="radio" aria-checked className="rounded-full border border-accent bg-accent-soft px-2.5 py-0.5 text-xs text-accent">
            {style}
          </span>
        )}
        {engine && (
          <button type="button" aria-expanded={more} onClick={() => setMore((v) => !v)} className="rounded-full border border-dashed border-line px-2.5 py-0.5 text-xs text-soft hover:border-accent">
            {t("More styles…")}
          </button>
        )}
      </div>
      {more && (
        <StyleSearch
          value={style}
          onChanged={reload}
          onPick={(id) => {
            setStyle(id);
            setMore(false);
          }}
        />
      )}
      {error && <p className="text-warn">{error}</p>}
      <pre className="max-h-64 overflow-auto whitespace-pre-wrap break-words rounded-lg border border-line bg-codebg p-3 text-xs leading-relaxed">{text ?? t("Loading…")}</pre>
      <button type="button" onClick={copy} disabled={!text} className="rounded-md bg-accent px-3 py-1.5 text-white disabled:opacity-40 dark:text-black">
        {t("Copy")}
      </button>
      <p className="text-xs text-soft">
        {engine
          ? t("Copied references keep the journal's italics when you paste them into Word. Check each reference against the journal's own rules before you submit.")
          : t("Journal names are not italicised in plain text. Check each reference against the journal's own rules before you submit.")}
      </p>
    </div>
  );
}
