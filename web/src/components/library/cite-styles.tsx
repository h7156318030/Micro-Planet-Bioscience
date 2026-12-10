"use client";

import { useCallback, useEffect, useState } from "react";
import { addCslStyle, deleteCslStyle, getCslStyles, paperCitation, paperCitationText, type CslStyle, type CslStyles, type ExportFormat } from "@/lib/api";
import { useI18n } from "@/lib/i18n";
import { inputCls } from "@/components/settings/ui";

/** The data formats beside the styles: a reference list is for reading, these are for another reference manager. */
export const DATA_FORMATS: { id: ExportFormat; label: string }[] = [
  { id: "bibtex", label: "BibTeX" },
  { id: "ris", label: "RIS" },
];
/** What is offered when the style engine is not installed: the library's own formatters. */
const NATIVE: CslStyle[] = [
  { id: "apa", title: "APA", kind: "independent" },
  { id: "ieee", title: "IEEE", kind: "independent" },
  { id: "vancouver", title: "Vancouver", kind: "independent" },
  { id: "harvard", title: "Harvard", kind: "independent" },
  { id: "gbt", title: "GB/T 7714", kind: "independent" },
];
const STYLE_KEY = "biomni.library.cite-style";

/** The short name on a chip: the style's title up to the first bracket or dash ("American Medical Association 11th edition" stays whole in the list). */
export function shortTitle(s: CslStyle): string {
  const known: Record<string, string> = {
    apa: "APA 7",
    ieee: "IEEE",
    "american-medical-association": "AMA",
    "nlm-citation-sequence": "NLM / Vancouver",
    "harvard-cite-them-right": "Harvard",
    "chicago-author-date": "Chicago",
    "modern-language-association": "MLA",
    nature: "Nature",
    science: "Science",
    cell: "Cell",
    "china-national-standard-gb-t-7714-2015-numeric": "GB/T 7714",
  };
  return known[s.id] ?? s.title.split(/\s[(–-]/)[0];
}

/** The list of styles from the server (once per page), and whether the style engine is there. */
export function useCslStyles() {
  const [styles, setStyles] = useState<CslStyles | null>(null);
  const reload = useCallback(() => {
    getCslStyles("", 1)
      .then(setStyles)
      .catch(() => setStyles({ available: false, common: [], mine: [], results: [], total: 0 }));
  }, []);
  useEffect(() => {
    const timer = setTimeout(reload, 0);
    return () => clearTimeout(timer);
  }, [reload]);
  const engine = styles?.available ?? false;
  const common = styles ? (engine ? [...styles.mine, ...styles.common] : NATIVE) : [];
  return { styles, engine, common, reload };
}

/** The style the person chose last, kept in this browser. */
export function useCiteStyle(): [string, (id: string) => void] {
  const [id, setId] = useState("apa");
  useEffect(() => {
    const timer = setTimeout(() => {
      try {
        const saved = localStorage.getItem(STYLE_KEY);
        if (saved) setId(saved);
      } catch {}
    }, 0);
    return () => clearTimeout(timer);
  }, []);
  const set = (next: string) => {
    setId(next);
    try {
      localStorage.setItem(STYLE_KEY, next);
    } catch {}
  };
  return [id, set];
}

/** The references of the chosen papers in a style: plain text and, for a CSL style, HTML with the italics the style asks for. */
export async function citations(ids: string[], style: string, engine: boolean): Promise<{ text: string; html?: string }> {
  if (style === "bibtex" || style === "ris" || !engine) return { text: (await paperCitationText(style as ExportFormat, ids)).trim() };
  const r = await paperCitation(ids, style);
  return { text: r.text.trim(), html: r.html };
}

/** Copies references to the clipboard as text and as HTML (a paste into Word keeps the italics); where the browser only allows text, text. */
export async function copyReferences(ids: string[], style: string, engine: boolean): Promise<void> {
  const { text, html } = await citations(ids, style, engine);
  if (html && typeof ClipboardItem !== "undefined" && navigator.clipboard.write) {
    try {
      await navigator.clipboard.write([new ClipboardItem({ "text/plain": new Blob([text], { type: "text/plain" }), "text/html": new Blob([html], { type: "text/html" }) })]);
      return;
    } catch {}
  }
  await navigator.clipboard.writeText(text);
}

/**
 * Search over all installed styles (about 10,000, journals included), and a way to add a style file of one's own. A pick calls `onPick`.
 */
export function StyleSearch({ value, onPick, onChanged }: { value: string; onPick: (id: string) => void; onChanged?: () => void }) {
  const { t } = useI18n();
  const [q, setQ] = useState("");
  const [rows, setRows] = useState<CslStyle[]>([]);
  const [total, setTotal] = useState(0);
  const [mine, setMine] = useState<CslStyle[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [tick, setTick] = useState(0);

  useEffect(() => {
    let live = true;
    const timer = setTimeout(() => {
      getCslStyles(q, 30)
        .then((r) => {
          if (!live) return;
          setRows(r.results);
          setTotal(r.total);
          setMine(r.mine);
        })
        .catch((e) => live && setError(e instanceof Error ? e.message : String(e)));
    }, 200);
    return () => {
      live = false;
      clearTimeout(timer);
    };
  }, [q, tick]);

  const upload = (file: File | undefined) => {
    if (!file) return;
    setError(null);
    file
      .text()
      .then((xml) => addCslStyle(xml))
      .then((s) => {
        setTick((n) => n + 1);
        onChanged?.();
        onPick(s.id);
      })
      .catch((e) => setError(e instanceof Error ? e.message : String(e)));
  };
  const remove = (s: CslStyle) => {
    if (!window.confirm(t("Remove your style “{name}”?", { name: s.title }))) return;
    deleteCslStyle(s.id)
      .then(() => {
        setTick((n) => n + 1);
        onChanged?.();
      })
      .catch((e) => setError(e instanceof Error ? e.message : String(e)));
  };

  return (
    <div className="space-y-2 rounded-lg border border-line bg-card p-2 text-sm" onClick={(e) => e.stopPropagation()}>
      <input
        value={q}
        onChange={(e) => setQ(e.target.value)}
        placeholder={t("Search {n} styles: a journal, Nature, GB/T 7714…", { n: total || "10,000" })}
        aria-label={t("Search citation styles")}
        className={`${inputCls} !py-1 text-xs`}
      />
      <ul className="max-h-44 overflow-y-auto">
        {rows.map((s) => (
          <li key={s.id} className="flex items-center gap-1">
            <button type="button" onClick={() => onPick(s.id)} className={`min-w-0 flex-1 truncate rounded px-2 py-1 text-left text-xs hover:bg-paper-2 ${value === s.id ? "font-medium text-accent" : ""}`} title={s.id}>
              {s.title}
              {s.kind === "journal" && <span className="ml-1 text-soft">({t("journal")})</span>}
            </button>
            {s.kind === "mine" && (
              <button type="button" onClick={() => remove(s)} aria-label={t("Remove")} className="px-1 text-xs text-soft hover:text-warn">
                ✕
              </button>
            )}
          </li>
        ))}
        {rows.length === 0 && <li className="px-2 py-1 text-xs text-soft">{t("No style matches.")}</li>}
      </ul>
      <div className="flex flex-wrap items-center gap-2 border-t border-line pt-2 text-xs">
        <label className="cursor-pointer rounded-md border border-line px-2 py-1 hover:border-accent">
          {t("Add a style file (.csl)")}
          <input type="file" accept=".csl,.xml" className="hidden" onChange={(e) => upload(e.target.files?.[0])} />
        </label>
        {mine.length > 0 && <span className="text-soft">{t("{n} of your own", { n: mine.length })}</span>}
      </div>
      {error && <p className="text-xs text-warn">{error}</p>}
    </div>
  );
}
