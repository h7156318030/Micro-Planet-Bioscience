"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import { ExportMenu } from "@/components/results/export-menu";
import { Markdown } from "@/components/ui/markdown";
import { defaultUrlTransform } from "react-markdown";
import { fileUrl, savePapersBatch, type AnswerChecks, type Artifact, type RefMeta } from "@/lib/api";
import { CheckCard } from "@/components/conversation/check-card";
import { RunSettings } from "@/components/conversation/run-settings";
import { answerProblems, splitAnswerNotes } from "@/lib/checks";
import { FileActions } from "@/components/results/file-actions";
import { numberCitations, type Reference, type Source } from "@/lib/citations";
import { hasMarkdownImage, linkArtifactsInMarkdown, linkBioIds, stripTrailingFileList } from "@/lib/bio-links";
import { untraceable } from "@/lib/trace";
import { useRefMeta } from "@/lib/use-ref-meta";
import { useI18n } from "@/lib/i18n";
import { usePreview } from "@/components/results/file-preview";
import { SaveLinkButton } from "@/components/library/save-to-library";

/** Markdown drops addresses it does not know, which includes a Windows file path ("F:/…/chart.png"); those are kept, everything else is
 *  filtered as before (javascript: and similar stay blocked). The page only turns them into links to its own files endpoint. */
function localPathOk(url: string): string {
  if (url.startsWith("artifact://")) return url;
  return /^[a-z]:[\\/]/i.test(url) ? url : defaultUrlTransform(url);
}

function AnswerImage({ url, alt, onOpen }: { url: string; alt: string; onOpen?: () => void }) {
  const { t } = useI18n();
  const [failed, setFailed] = useState(false);
  if (failed)
    return (
      <span className="my-1 inline-block text-xs text-soft">{alt ? t("(image cannot be displayed: {alt})", { alt }) : t("(image cannot be displayed)")}</span>
    );
  // eslint-disable-next-line @next/next/no-img-element
  const img = <img src={url} alt={alt} onError={() => setFailed(true)} className="my-2 max-h-[28rem] max-w-full rounded-md border border-line bg-white" />;
  if (!onOpen) return img;
  return (
    <button type="button" onClick={onOpen} className="my-2 block max-w-full cursor-zoom-in overflow-hidden rounded-md border border-line bg-white transition-shadow hover:shadow-md">
      {/* eslint-disable-next-line @next/next/no-img-element */}
      <img src={url} alt={alt} onError={() => setFailed(true)} className="block max-h-[28rem] max-w-full" />
    </button>
  );
}

const VIDEO = /\.(mp4|webm|mov)(\?|#|$)/i;

/** The pictures and videos the task made, under the answer in one even grid: every picture is the same size (fit inside a 4:3 frame), with its
 *  name under it; a click opens it in the preview. A picture already shown inside the answer text is not repeated here. */
function FigureGallery({ items, inMarkdown }: { items: Artifact[]; inMarkdown: string }) {
  const { t } = useI18n();
  const open = usePreview();
  const shown = items.filter((a) => !hasMarkdownImage(inMarkdown, a.name));
  if (shown.length === 0) return null;
  return (
    <section className="mt-4" aria-label={t("Figures")}>
      <h4 className="mb-2 text-xs font-medium text-soft">{t("Figures ({n})", { n: shown.length })}</h4>
      <div className="grid grid-cols-2 gap-3 sm:grid-cols-3">
        {shown.map((a) => (
          <figure key={a.path} className="min-w-0">
            {a.kind === "video" ? (
              <video src={fileUrl(a.path)} controls preload="metadata" className="aspect-[4/3] w-full rounded-md border border-line bg-white object-contain" />
            ) : (
              <button
                type="button"
                onClick={() => (open ? open(a) : window.open(fileUrl(a.path), "_blank", "noopener"))}
                className="block w-full overflow-hidden rounded-xl border border-line bg-card shadow-xs transition-all hover:border-accent/70 hover:shadow-md"
              >
                {/* eslint-disable-next-line @next/next/no-img-element */}
                <img src={fileUrl(a.path)} alt={a.name} loading="lazy" className="aspect-[4/3] w-full object-contain" />
              </button>
            )}
            <figcaption className="mt-1 truncate text-xs text-soft" title={a.name}>
              {a.name}
            </figcaption>
          </figure>
        ))}
      </div>
    </section>
  );
}

function extBadge(name: string): { label: string; cls: string } | null {
  const ext = name.split(".").pop()?.toLowerCase() ?? "";
  if (ext === "pptx" || ext === "ppt") return { label: "PPT", cls: "bg-orange-500/12 text-orange-700 border-orange-500/25 dark:text-orange-300" };
  if (ext === "docx" || ext === "doc") return { label: "DOC", cls: "bg-blue-500/12 text-blue-700 border-blue-500/25 dark:text-blue-300" };
  if (ext === "xlsx" || ext === "xls") return { label: "XLS", cls: "bg-emerald-500/12 text-emerald-700 border-emerald-500/25 dark:text-emerald-300" };
  if (ext === "csv" || ext === "tsv") return { label: "CSV", cls: "bg-teal-500/12 text-teal-700 border-teal-500/25 dark:text-teal-300" };
  if (ext === "pdf") return { label: "PDF", cls: "bg-rose-500/12 text-rose-700 border-rose-500/25 dark:text-rose-300" };
  if (ext === "png" || ext === "jpg" || ext === "jpeg" || ext === "svg" || ext === "webp") {
    return { label: "IMG", cls: "bg-accent-soft text-accent border-accent/25" };
  }
  return null;
}

function ArtifactIcon({ kind, name }: { kind?: string; name?: string }) {
  const badge = name ? extBadge(name) : null;
  if (badge) {
    return (
      <span className={`inline-flex shrink-0 items-center rounded border px-1.5 py-0.5 text-[10px] font-semibold tracking-wider leading-none ${badge.cls}`}>
        {badge.label}
      </span>
    );
  }
  if (kind === "image") {
    return (
      <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.9" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true" className="shrink-0 text-accent">
        <rect x="3" y="3" width="18" height="18" rx="3" />
        <circle cx="8.5" cy="8.5" r="1.5" />
        <path d="m21 15-5-5L5 21" />
      </svg>
    );
  }
  if (kind === "table") {
    return (
      <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.9" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true" className="shrink-0 text-accent">
        <rect x="3" y="3" width="18" height="18" rx="2" />
        <path d="M3 9h18M3 15h18M9 3v18" />
      </svg>
    );
  }
  return (
    <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.9" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true" className="shrink-0 text-accent">
      <path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z" />
      <path d="M14 2v6h6" />
    </svg>
  );
}

/** Clickable deliverable cards right under the answer so key outputs open with a single click. */
function DeliverableBar({ items }: { items: Artifact[] }) {
  const { t } = useI18n();
  const open = usePreview();
  if (items.length === 0) return null;
  return (
    <div className="mt-4 flex flex-wrap items-center gap-2" aria-label={t("Result files")}>
      {items.map((a) => (
        <button
          key={a.path}
          type="button"
          onClick={() => (open ? open(a) : window.open(fileUrl(a.path), "_blank", "noopener"))}
          className="group inline-flex max-w-full items-center gap-2 rounded-xl border border-line/90 bg-card px-3 py-2 text-xs font-medium text-ink shadow-xs transition-all hover:border-accent/60 hover:bg-accent-soft/45 hover:text-accent"
          title={a.name}
        >
          <ArtifactIcon kind={a.kind} name={a.name} />
          <span className="max-w-[20rem] truncate">{a.name}</span>
          <span className="text-[11px] text-soft transition-transform group-hover:translate-x-0.5 group-hover:-translate-y-0.5 group-hover:text-accent">↗</span>
        </button>
      ))}
    </div>
  );
}

const BIO_LINK_HOST = /^https:\/\/(clinicaltrials\.gov\/study\/NCT\d+|pmc\.ncbi\.nlm\.nih\.gov\/articles\/PMC\d+|www\.uniprot\.org\/uniprotkb\/|www\.rcsb\.org\/structure\/|www\.ebi\.ac\.uk\/chembl\/|arxiv\.org\/abs\/)/i;

/** A picture or video the answer points at: web addresses as they are, a file on this machine through the files endpoint. */
function mediaUrl(src: string): string {
  if (/^(https?:|data:|blob:)/i.test(src)) return src;
  return fileUrl(src);
}

const KIND_LABEL = { paper: "Paper", db: "Database", web: "Web" } as const;

/** "https://www.example.org/a/b/c" -> "example.org/a/b/c", cut to `max` characters like the inline chips. */
export function shortUrl(href: string | undefined, max = 24): string {
  if (!href) return "";
  const s = href.replace(/^https?:\/\/(www\.)?/, "").replace(/\/$/, "");
  return s.length > max ? `${s.slice(0, max)}…` : s;
}

/** What the inline chip says: a short, recognisable name for the source (not a truncated host name). */
function chipLabel(href: string, ref?: Reference): string {
  if (ref?.key.startsWith("pmid:")) return `PubMed ${ref.key.slice(5)}`;
  if (ref?.key.startsWith("doi:")) {
    const doi = ref.key.slice(4);
    return `DOI ${doi.length > 22 ? `${doi.slice(0, 22)}…` : doi}`;
  }
  if (ref?.kind === "db") return ref.label;
  return shortUrl(href, 26);
}

/** The places a source can be opened, each a link of its own with its own name: a paper is PubMed and DOI, a database entry or page is just itself. */
function sourceLinks(ref: Reference | undefined, href: string, metaDoi?: string): { label: string; href: string }[] {
  const out: { label: string; href: string }[] = [];
  if (ref?.key.startsWith("pmid:")) out.push({ label: "PubMed", href: `https://pubmed.ncbi.nlm.nih.gov/${ref.key.slice(5)}/` });
  const doi = ref?.key.startsWith("doi:") ? ref.key.slice(4) : ref?.doi || metaDoi;
  if (doi) out.push({ label: "DOI", href: `https://doi.org/${doi}` });
  if (!out.length) out.push({ label: shortUrl(href, 40), href });
  return out;
}

function Favicon({ href }: { href?: string }) {
  // A neutral dot instead of fetching icons from a third-party service for every cited site.
  return <span aria-hidden="true" className="inline-block h-3.5 w-3.5 rounded-full bg-accent-soft align-[-2px]" title={href ? new URL(href, "http://x").hostname : ""} />;
}

/** Inline citation: a small rounded chip with the shortened address, right after the claim it supports. */
function CitationChip({ href, refItem, meta }: { href: string; refItem?: Reference; meta?: RefMeta }) {
  const { t } = useI18n();
  const title = meta?.title || refItem?.title || refItem?.label || href;
  const byline = [meta?.authors, meta?.journal, meta?.year].filter(Boolean).join(" · ");
  return (
    <span className="group/cite relative mx-[1px] inline-block align-baseline">
      <a
        href={href}
        target="_blank"
        rel="noreferrer"
        className="inline-block max-w-[16rem] truncate rounded-full border border-line/90 bg-panel px-2.5 py-0.5 align-middle text-[11.5px] font-medium leading-[1.35] text-ink-2 no-underline transition-colors hover:border-accent/60 hover:bg-accent-soft hover:text-accent"
      >
        {chipLabel(href, refItem)}
      </a>
      <span className="pointer-events-none invisible absolute bottom-full left-0 z-30 w-80 max-w-[80vw] rounded-xl border border-line bg-card p-3.5 text-left text-xs font-normal leading-snug text-ink opacity-0 shadow-xl transition-opacity before:absolute before:inset-x-0 before:-bottom-2 before:h-2 before:content-[''] group-hover/cite:pointer-events-auto group-hover/cite:visible group-hover/cite:opacity-100 mb-1.5">
        <span className="mb-1 block text-xs text-soft">
          {t("Source")}
          {refItem?.weak ? t(" · not in this run's tool output") : ""}
        </span>
        <span className="flex gap-2">
          <Favicon href={href} />
          <span className="min-w-0">
            <span className="block text-sm font-medium leading-snug">
              {refItem ? `${refItem.n}. ` : ""}
              {title}
            </span>
            {byline && <span className="mt-0.5 block text-soft">{byline}</span>}
            <span className="mt-1.5 flex flex-wrap items-center gap-x-3 gap-y-0.5">
              {sourceLinks(refItem, href, meta?.doi).map((l) => (
                <a key={l.href} href={l.href} target="_blank" rel="noreferrer" className="text-accent underline-offset-2 hover:underline">
                  {l.label} ↗
                </a>
              ))}
            </span>
          </span>
        </span>
      </span>
    </span>
  );
}

/** The project the person is working in (the workspace keeps it here): papers saved from an answer are linked to it, so the project's own list of papers has them. "" for none. */
function workingProject(): string {
  try {
    const p = localStorage.getItem("project") ?? "";
    return p === "quick" || p === "all" ? "" : p;
  } catch {
    return "";
  }
}

function References({ refs, meta }: { refs: Reference[]; meta: Record<string, RefMeta> }) {
  const { t } = useI18n();
  const [open, setOpen] = useState(false);
  const [saving, setSaving] = useState(false);
  const [saved, setSaved] = useState<string | null>(null);
  const [one, setOne] = useState<Record<string, string>>({});
  if (!refs.length) return null;
  const bad = refs.filter((r) => !r.verified && !r.weak).length;
  // The papers this answer cites that have a PMID or DOI (and were found in the tool output or confirmed to exist).
  const savable = (r: Reference) => (r.key.startsWith("pmid:") || r.key.startsWith("doi:")) && (r.verified || r.weak);
  const importable = refs.filter(savable);
  /** One paper into the library, when the user presses its button. Its line then says whether it was added or already there. */
  const saveOne = (r: Reference) => {
    setOne((s) => ({ ...s, [r.key]: t("Saving…") }));
    savePapersBatch(r.key.slice(r.key.indexOf(":") + 1), "", workingProject())
      .then((res) => {
        const item = res.results[0];
        const text = !item || item.status === "error" ? item?.error || t("Could not save this paper.") : item.status === "existed" ? t("Already in the library") : t("Saved to the library");
        setOne((s) => ({ ...s, [r.key]: text }));
      })
      .catch((e) => setOne((s) => ({ ...s, [r.key]: e instanceof Error ? e.message : String(e) })));
  };
  const addToLibrary = () => {
    const text = importable.map((r) => r.key.slice(r.key.indexOf(":") + 1)).join("\n");
    setSaving(true);
    savePapersBatch(text, "", workingProject())
      .then((r) => setSaved(t("{n} added to the paper library.", { n: r.added })))
      .catch((e) => setSaved(e instanceof Error ? e.message : String(e)))
      .finally(() => setSaving(false));
  };
  return (
    <div className="mt-3">
      <button
        type="button"
        onClick={() => setOpen((o) => !o)}
        className="inline-flex items-center gap-1.5 rounded-full border border-line bg-card px-3 py-1 text-sm hover:border-accent"
        aria-expanded={open}
      >
        {t("Sources & references")} <span className="text-soft">({refs.length})</span>
        <span className={`text-xs text-soft transition-transform ${open ? "rotate-180" : ""}`}>⌃</span>
      </button>
      {bad > 0 && <span className="ml-2 text-xs text-warn">{t("{n} could not be verified", { n: bad })}</span>}
      {importable.length > 0 && (
        <button
          type="button"
          onClick={addToLibrary}
          disabled={saving}
          className="ml-2 rounded-full border border-line px-3 py-1 text-sm text-soft hover:border-accent hover:text-ink disabled:opacity-40"
        >
          {saving ? t("Adding…") : t("Add these to the paper library")}
        </button>
      )}
      {saved && <span className="ml-2 text-xs text-soft">{saved}</span>}
      {open && (
        <ol className="mt-4 space-y-4 text-lead">
          {refs.map((r) => {
            const m = meta[r.key];
            const ok = r.verified || r.weak;
            const title = m?.title || r.title || r.label;
            const byline = [m?.authors, m?.journal, m?.year].filter(Boolean).join(" · ");
            return (
              <li key={r.n} className="flex gap-2">
                <span className={`w-6 shrink-0 text-right ${ok ? "text-soft" : "text-warn"}`}>{r.n}.</span>
                <div className="min-w-0 flex-1">
                  {ok ? (
                    <a href={r.href} target="_blank" rel="noreferrer" className="break-words leading-snug text-ink hover:text-accent">
                      {title}
                    </a>
                  ) : (
                    <span className="break-words text-warn">
              {`${r.label}${t("(could not be verified: not found in tool output, PubMed, Crossref or the web; do not rely on it)")}`}
                    </span>
                  )}
                  {ok && byline && <div className="mt-0.5 text-xs text-soft">{byline}</div>}
                  {ok && (
                    <div className="mt-0.5 flex flex-wrap items-center gap-x-3 gap-y-0.5 text-xs">
                      {sourceLinks(r, r.href ?? "", m?.doi).map((l) => (
                        <a key={l.href} href={l.href} target="_blank" rel="noreferrer" className="text-accent underline-offset-2 hover:underline">
                          {l.label} ↗
                        </a>
                      ))}
                      <span className="rounded bg-codebg px-1.5 text-soft">{t(KIND_LABEL[r.kind])}</span>
                      {r.weak && <span className="rounded bg-codebg px-1.5 text-soft">{t("not in this run's tool output, but confirmed to exist")}</span>}
                    </div>
                  )}
                  {/* A page or a regulation (anything without a PMID or DOI) is saved by its address. */}
                  {ok && !savable(r) && r.href && (
                    <div className="mt-1 text-xs">
                      <SaveLinkButton url={r.href} title={m?.title || r.title || ""} className="rounded-md border border-line px-2 py-0.5 text-soft hover:border-accent hover:text-ink" />
                    </div>
                  )}
                  {savable(r) && (
                    <div className="mt-1 text-xs">
                      {one[r.key] ? (
                        <span className="text-soft">{one[r.key]}</span>
                      ) : (
                        <button type="button" onClick={() => saveOne(r)} className="rounded-md border border-line px-2 py-0.5 text-soft hover:border-accent hover:text-ink">
                          {t("Save to the library")}
                        </button>
                      )}
                    </div>
                  )}
                </div>
              </li>
            );
          })}
        </ol>
      )}
    </div>
  );
}

function RatingTrigger({
  rating,
  open,
  onToggle,
}: {
  rating: { score: number | null; comment: string } | null;
  open: boolean;
  onToggle: () => void;
}) {
  const { t } = useI18n();
  const saved = rating?.score != null || !!rating?.comment;
  const label = saved ? `${rating?.score ?? "–"}/5` : t("Rate");
  const title = saved ? t("Rated {n}/5", { n: rating?.score ?? "–" }) : t("Rate this answer");
  return (
    <button
      type="button"
      onClick={onToggle}
      aria-expanded={open}
      title={title}
      className={`inline-flex h-7 items-center gap-1.5 rounded-lg px-2 text-xs transition-colors hover:bg-panel hover:text-ink ${saved || open ? "text-accent" : "text-soft"}`}
    >
      <svg
        width="14"
        height="14"
        viewBox="0 0 24 24"
        fill={saved ? "currentColor" : "none"}
        stroke="currentColor"
        strokeWidth="1.8"
        strokeLinecap="round"
        strokeLinejoin="round"
        aria-hidden="true"
        className="shrink-0"
      >
        <path d="M12 3l2.9 5.88L21.4 9.8l-4.7 4.58 1.11 6.47L12 17.77l-5.81 3.08 1.11-6.47-4.7-4.58 6.5-.92L12 3z" />
      </svg>
      <span className="tabular-nums">{label}</span>
    </button>
  );
}

/**
 * The user's 1-5 score and an optional comment for this answer. The score and comment teach the app (see learning.py); the comment about
 * a weak answer becomes a note for the project, so the same complaint is not repeated.
 */
function RatingPanel({
  rating,
  onRate,
  onClose,
}: {
  rating: { score: number | null; comment: string } | null;
  onRate: (score: number | null, comment: string) => void;
  onClose: () => void;
}) {
  const { t } = useI18n();
  const [score, setScore] = useState<number | null>(rating?.score ?? null);
  const [comment, setComment] = useState(rating?.comment ?? "");
  useEffect(() => {
    setScore(rating?.score ?? null);
    setComment(rating?.comment ?? "");
  }, [rating?.score, rating?.comment]);
  return (
    <div className="mt-2 flex w-full flex-col gap-2 rounded-lg border border-line bg-card p-3">
      <div className="flex flex-wrap items-center gap-1" role="radiogroup" aria-label={t("Score")}>
        <span className="mr-1 text-xs text-soft">{t("Score")}</span>
        {[1, 2, 3, 4, 5].map((n) => (
          <button
            key={n}
            type="button"
            role="radio"
            aria-checked={score === n}
            onClick={() => setScore(n)}
            className={`h-8 w-8 rounded-md border text-sm transition-colors ${score === n ? "border-accent bg-accent text-white" : "border-line text-soft hover:text-ink"}`}
          >
            {n}
          </button>
        ))}
      </div>
      <textarea
        value={comment}
        onChange={(e) => setComment(e.target.value)}
        maxLength={1000}
        rows={2}
        placeholder={t("What was wrong or what would help next time? (optional)")}
        className="w-full rounded-md border border-line bg-paper p-2 text-sm"
      />
      <div className="flex items-center gap-2">
        <button
          type="button"
          disabled={score == null && !comment.trim()}
          onClick={() => {
            onRate(score, comment.trim());
            onClose();
          }}
          className="rounded-md bg-accent px-3 py-1 text-xs font-medium text-white disabled:opacity-50"
        >
          {t("Save rating")}
        </button>
        <button type="button" onClick={onClose} className="rounded-md px-2 py-1 text-xs text-soft hover:text-ink">
          {t("Cancel")}
        </button>
      </div>
    </div>
  );
}

/** The assistant's answer as plain text on the page (no card), with the action row and the References pill under it. */
export function AnswerCard({
  turnId,
  text,
  checks,
  fallback,
  quick,
  ledger,
  sourceText = [],
  onReview,
  reviewing,
  hasReview,
  onFork,
  rating = null,
  onRate,
  callInfo = "",
  callDetail = "",
  media = [],
  deliverables = [],
  onSaveWorldModel,
  hideBadge = false,
}: {
  turnId: string;
  text: string;
  /** What is still wrong after the one correction round, as data. When present, the notes the server appended to the text are shown as a list instead. */
  checks?: AnswerChecks;
  fallback?: boolean;
  quick?: boolean;
  ledger: Source[];
  sourceText?: string[];
  onReview?: () => void;
  reviewing?: boolean;
  hasReview?: boolean;
  onFork?: (text: string) => void;
  onSaveWorldModel?: (text: string) => Promise<string | void>;
  vote?: "up" | "down" | null;
  onVote?: (v: "up" | "down" | null) => void;
  rating?: { score: number | null; comment: string } | null;
  onRate?: (score: number | null, comment: string) => void;
  callInfo?: string;
  /** The full detail of the model calls, shown when the short line is hovered. */
  callDetail?: string;
  media?: Artifact[];
  deliverables?: Artifact[];
  hideBadge?: boolean;
}) {
  const { t } = useI18n();
  const openPreview = usePreview();
  const allDeliverables = useMemo(() => {
    const byPath = new Map<string, Artifact>();
    for (const a of [...media, ...deliverables]) byPath.set(a.path, a);
    return [...byPath.values()];
  }, [media, deliverables]);
  const deliverableByName = useMemo(() => new Map(allDeliverables.map((a) => [a.name, a])), [allDeliverables]);
  // The check notes at the end of the text are shown as a list when the structured problems came with it; the rest of the text is the answer.
  const body = useMemo(() => (checks ? splitAnswerNotes(text).body : text), [text, checks]);
  const problems = useMemo(() => answerProblems(checks), [checks]);
  const first = useMemo(() => numberCitations(body, ledger), [body, ledger]);
  const meta = useRefMeta(first.refs);
  const withTitles = useMemo(
    () => ledger.map((s) => (meta[s.key]?.title ? { ...s, title: meta[s.key].title } : s)),
    [ledger, meta],
  );
  const cited = useMemo(() => numberCitations(body, withTitles, meta), [body, withTitles, meta]);
  const renderedMarkdown = useMemo(() => {
    const names = [...deliverableByName.keys()];
    const cleaned = stripTrailingFileList(cited.markdown, names);
    const withBio = linkBioIds(cleaned);
    return linkArtifactsInMarkdown(withBio, names);
  }, [cited.markdown, deliverableByName]);
  const galleryItems = useMemo(() => media.filter((a) => !hasMarkdownImage(renderedMarkdown, a.name)), [media, renderedMarkdown]);
  const barDeliverables = useMemo(() => {
    const galleryPaths = new Set(galleryItems.map((a) => a.path));
    return allDeliverables.filter((a) => !galleryPaths.has(a.path));
  }, [allDeliverables, galleryItems]);
  // The background number check: the answer's figures against what the tools returned in this task (lib/trace.ts). Nothing is checked when no tool ran.
  const checked = useMemo(() => (sourceText.length ? untraceable(body, sourceText) : { checked: 0, missing: [] as string[] }), [body, sourceText]);

  const components = useMemo(
    () => ({
      img: ({ src, alt }: { src?: string | Blob; alt?: string }) => {
        if (typeof src !== "string") return null;
        const clean = src.replace(/^(?:\.\/|\.\\)/, "");
        const base = clean.split(/[\\/]/).pop() ?? clean;
        const art = deliverableByName.get(base) ?? deliverableByName.get(decodeURIComponent(base));
        const url = art ? fileUrl(art.path) : mediaUrl(src);
        return url ? (
          <AnswerImage
            url={url}
            alt={alt ?? ""}
            onOpen={art ? () => (openPreview ? openPreview(art) : window.open(fileUrl(art.path), "_blank", "noopener")) : undefined}
          />
        ) : null;
      },
      a: ({ href, children }: { href?: string; children?: React.ReactNode }) => {
        if (href && VIDEO.test(href)) {
          return <video src={mediaUrl(href)} controls preload="metadata" className="my-2 max-h-[28rem] max-w-full rounded-md border border-line" />;
        }
        if (href === "#unverified") {
          return (
            <span className="font-medium text-warn" title={t("Could not verify: this source is not in the tool output")}>
              {children}
            </span>
          );
        }
        if (href && href.startsWith("artifact://")) {
          const name = decodeURIComponent(href.slice("artifact://".length));
          const art = deliverableByName.get(name);
          if (art) {
            return (
              <button
                type="button"
                onClick={() => (openPreview ? openPreview(art) : window.open(fileUrl(art.path), "_blank", "noopener"))}
                className="mx-0.5 inline-flex items-center gap-1.5 rounded-md border border-accent/35 bg-accent-soft/55 px-2 py-0.5 align-baseline text-[12.5px] font-medium text-accent transition-colors hover:border-accent hover:bg-accent-soft"
              >
                <ArtifactIcon kind={art.kind} name={art.name} />
                <span>{children}</span>
                <span className="text-[10.5px] opacity-75">↗</span>
              </button>
            );
          }
        }
        // a link to a file the agent made (a deck, a table): served by the files endpoint, opens as a download
        if (href && (/^[a-z]:[\\/]/i.test(href) || /^[^:#?\s]+\.(pptx|xlsx|docx|csv|tsv|pdf|png|jpe?g|gif|html|md|txt|zip)$/i.test(href))) {
          return (
            <span className="inline-flex flex-wrap items-baseline gap-x-3">
              <a href={fileUrl(href)} target="_blank" rel="noreferrer">
                {children}
              </a>
              <FileActions path={href} compact />
            </span>
          );
        }
        const label = Array.isArray(children) ? children.join("") : String(children ?? "");
        const m = /^\[(\d+)\]$/.exec(label);
        if (!m || !href) {
          if (href && BIO_LINK_HOST.test(href)) {
            return (
              <a
                href={href}
                target="_blank"
                rel="noreferrer"
                className="mx-[1px] inline-flex items-center gap-0.5 rounded-full border border-line/90 bg-panel px-2 py-0.5 align-baseline text-[12px] font-medium leading-[1.3] text-accent no-underline transition-colors hover:border-accent/60 hover:bg-accent-soft"
              >
                <span>{children}</span>
                <span className="text-[10px] opacity-70" aria-hidden="true">↗</span>
              </a>
            );
          }
          return (
            <a href={href} target="_blank" rel="noreferrer">
              {children}
            </a>
          );
        }
        const refItem = cited.refs[Number(m[1]) - 1];
        return <CitationChip href={href} refItem={refItem} meta={refItem ? meta[refItem.key] : undefined} />;
      },
    }),
    [cited.refs, deliverableByName, meta, openPreview, t],
  );

  const [copied, setCopied] = useState(false);
  const [showSettings, setShowSettings] = useState(false);
  const [ratingOpen, setRatingOpen] = useState(false);
  const [wmState, setWmState] = useState<"idle" | "saving" | "saved">("idle");
  const [wmMsg, setWmMsg] = useState("");
  const section = useRef<HTMLElement>(null);

  return (
    <section ref={section} data-answer className="pt-1">
      {!hideBadge && (
        <div className="mb-2 flex items-center select-none">
          <span className="inline-flex size-5 items-center justify-center rounded-md bg-accent-soft text-accent" aria-hidden="true">
            <svg width="13" height="13" viewBox="0 0 28 28">
              <circle cx="14" cy="14" r="11.5" fill="none" stroke="currentColor" strokeWidth="2.2" />
              <path d="M14 5.5c-4.2 2.6-5.6 7.4-3 11.2 1.6 2.3 4.6 3.4 7.2 2.2M14 5.5c3.4 1.6 5 5.2 3.8 8.4" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" />
              <circle cx="14" cy="14" r="2.2" fill="currentColor" />
            </svg>
          </span>
        </div>
      )}
      {fallback && <p className="mb-1 text-xs text-soft">{t("(no formal answer marker was received; the model's raw output follows)")}</p>}
      {quick && (
        <p className="mb-1 text-xs text-soft">
          {t(
            "Quick answer: from the model's own knowledge, with no search and no tools run. If you need it checked, say in your question that literature or data should be looked up.",
          )}
        </p>
      )}
      <div className="md">
        <Markdown components={components} urlTransform={localPathOk}>
          {renderedMarkdown}
        </Markdown>
      </div>
      <FigureGallery items={galleryItems} inMarkdown={renderedMarkdown} />
      <DeliverableBar items={barDeliverables} />
      <CheckCard title={t("Problems still open after the correction")} problems={problems} hint={t("The task was sent back once to correct these. Do not rely on the parts they name.")} />
      {checked.checked > 0 && checked.missing.length > 0 && (
        <p className="mt-2.5 text-[11.5px] text-soft">
          {t("Not found in this task's tool output: {list}", { list: checked.missing.join(", ") })}
        </p>
      )}
      <References refs={cited.refs} meta={meta} />
      <div className="mt-3 flex flex-wrap items-center gap-1.5 text-xs">
        {onRate && <RatingTrigger rating={rating} open={ratingOpen} onToggle={() => setRatingOpen((v) => !v)} />}
        <button
          type="button"
          title={copied ? t("Copied") : t("Copy answer")}
          aria-label={t("Copy answer")}
          onClick={async () => {
            await navigator.clipboard.writeText(text);
            setCopied(true);
            setTimeout(() => setCopied(false), 1200);
          }}
          className="inline-flex h-7 w-7 items-center justify-center rounded-lg text-soft transition-colors hover:bg-panel hover:text-ink"
        >
          {copied ? (
            <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.1" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true" className="text-accent">
              <path d="M5 12.5l4.5 4.5L19 7.5" />
            </svg>
          ) : (
            <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.9" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
              <rect x="9" y="9" width="11" height="11" rx="2" />
              <path d="M5 15V6a2 2 0 0 1 2-2h9" />
            </svg>
          )}
        </button>
        {onSaveWorldModel && (
          <button
            type="button"
            disabled={wmState === "saving"}
            onClick={async () => {
              setWmState("saving");
              setWmMsg("");
              try {
                const msg = await onSaveWorldModel(body);
                setWmState("saved");
                if (msg) setWmMsg(msg);
                setTimeout(() => setWmState("idle"), 3000);
              } catch {
                setWmState("idle");
              }
            }}
            className="inline-flex h-7 items-center gap-1 rounded-lg border border-line/80 bg-transparent px-2.5 text-xs text-soft transition-colors hover:border-accent/50 hover:bg-panel hover:text-ink disabled:opacity-50"
            title={t("Extract findings and hypotheses into this project's Research Model")}
          >
            {wmState === "saving"
              ? t("Saving…")
              : wmState === "saved"
                ? `✓ ${wmMsg || t("Saved to Research Model")}`
                : `+ ${t("Add to Research Model")}`}
          </button>
        )}
        <details className="group relative">
          <summary
            aria-label={t("More actions")}
            title={t("More actions")}
            className="inline-flex h-7 w-7 cursor-pointer list-none items-center justify-center rounded-lg text-soft transition-colors hover:bg-panel hover:text-ink marker:content-none"
          >
            <svg width="14" height="14" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true">
              <circle cx="5" cy="12" r="1.75" />
              <circle cx="12" cy="12" r="1.75" />
              <circle cx="19" cy="12" r="1.75" />
            </svg>
          </summary>
          <div className="absolute left-0 z-20 mt-1 flex min-w-48 flex-col gap-0.5 rounded-lg border border-line bg-card p-1.5 text-sm shadow-lg">
            {onReview && (
              <button
                type="button"
                onClick={onReview}
                disabled={reviewing || hasReview}
                className="rounded-md px-2 py-1 text-left text-soft hover:bg-codebg hover:text-ink disabled:opacity-50"
              >
                ☑ {reviewing ? t("Reviewing…") : hasReview ? t("Reviewed") : t("Review")}
              </button>
            )}
            <ExportMenu markdown={cited.markdown} refs={cited.refs} meta={meta} target={section} />
            <button
              type="button"
              onClick={() => setShowSettings((v) => !v)}
              aria-expanded={showSettings}
              className={`rounded-md px-2 py-1 text-left hover:bg-codebg hover:text-ink ${showSettings ? "text-accent" : "text-soft"}`}
            >
              ⚙ {t("Settings used")}
            </button>
            {onFork && (
              <button type="button" onClick={() => onFork(text)} className="rounded-md px-2 py-1 text-left text-soft hover:bg-codebg hover:text-ink">
                {t("⑂ Start a new task from here")}
              </button>
            )}
          </div>
        </details>
        {callInfo && (
          <span className="ml-auto truncate text-[11.5px] text-soft/80" title={callDetail || t("What the model calls in this task actually used (reported by the server)")}>
            {callInfo}
          </span>
        )}
      </div>
      {onRate && ratingOpen && (
        <RatingPanel rating={rating} onRate={onRate} onClose={() => setRatingOpen(false)} />
      )}
      {showSettings && (
        <div className="mt-2 rounded-lg border border-line bg-card p-3">
          <RunSettings taskId={turnId} />
        </div>
      )}
    </section>
  );
}
