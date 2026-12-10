"use client";

import { useState } from "react";
import { getPaperStructure, paperStructureMarkdownUrl, type PaperStructure } from "@/lib/api";
import { clipRows, outline, splitTable, summaryParts, warningKind } from "@/lib/paper-structure";
import { useI18n } from "@/lib/i18n";

const ROWS_SHOWN = 12;

/** The structure of a saved paper's PDF: its headings, its tables as real tables with their captions, its figure captions, and the text
 *  in reading order (two-column pages are read left column first). Read on a click, from the PDF on this computer. Only checked on made-up
 *  papers so far; a scan has no text layer and says so. */
export function PaperStructurePanel({ paperId }: { paperId: string }) {
  const { t } = useI18n();
  const [open, setOpen] = useState(false);
  const [data, setData] = useState<PaperStructure | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [allRows, setAllRows] = useState<Record<number, boolean>>({});

  const toggle = async () => {
    const next = !open;
    setOpen(next);
    if (!next || data || loading) return;
    setLoading(true);
    setError(null);
    try {
      setData(await getPaperStructure(paperId));
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setLoading(false);
    }
  };

  const summary = data ? summaryParts(data) : null;
  return (
    <div className="mt-3">
      <button type="button" onClick={toggle} aria-expanded={open} className="rounded-md border border-line px-2 py-0.5 text-xs hover:border-accent">
        {open ? t("Hide structure") : t("Read structure")}
      </button>
      {open && (
        <div className="mt-2 space-y-3 text-sm">
          {loading && <p className="text-xs text-soft">{t("Reading the PDF…")}</p>}
          {error && <p className="text-xs text-warn">{error}</p>}
          {data && summary && (
            <>
              <p className="text-xs text-soft">{t(summary.key, summary.vars)}</p>
              {data.warnings.map((w, i) => (
                <p key={i} className="text-xs text-warn">
                  {warningKind(w) === "scan" ? t("This PDF has no text layer (a scan?), so its structure cannot be read. It needs OCR first.") : w}
                </p>
              ))}
              {data.sections.length > 0 && (
                <details>
                  <summary className="cursor-pointer text-xs font-medium">{t("Headings")}</summary>
                  <ul className="mt-1 space-y-0.5 text-xs">
                    {outline(data.sections).map((s, i) => (
                      <li key={i} className={s.indent ? "pl-4" : "font-medium"}>
                        {s.title} <span className="text-soft">· {t("page {n}", { n: s.page })}</span>
                      </li>
                    ))}
                  </ul>
                </details>
              )}
              {data.tables.map((tb, i) => {
                const { header, body } = splitTable(tb.rows);
                const clipped = allRows[i] ? { shown: clipRows(body, body.length).shown, hidden: 0 } : clipRows(body, ROWS_SHOWN);
                return (
                  <figure key={i} className="space-y-1">
                    <figcaption className="text-xs">
                      <span className="font-medium">{tb.label || t("Table (no caption found)")}</span>
                      {tb.caption && <span className="ml-1 text-soft">{tb.caption}</span>}
                      <span className="ml-1 text-soft">· {t("page {n}", { n: tb.page })}</span>
                    </figcaption>
                    <div className="overflow-x-auto rounded-md border border-line">
                      <table className="min-w-full text-left text-xs">
                        {header && (
                          <thead className="bg-paper">
                            <tr>
                              {header.map((h, c) => (
                                <th key={c} className="border-b border-line px-2 py-1 font-medium">
                                  {h}
                                </th>
                              ))}
                            </tr>
                          </thead>
                        )}
                        <tbody>
                          {clipped.shown.map((r, ri) => (
                            <tr key={ri} className="odd:bg-card">
                              {r.map((cell, c) => (
                                <td key={c} className="border-t border-line px-2 py-1 align-top">
                                  {cell}
                                </td>
                              ))}
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                    {clipped.hidden > 0 && (
                      <button type="button" onClick={() => setAllRows((s) => ({ ...s, [i]: true }))} className="text-xs text-accent hover:underline">
                        {t("Show {n} more rows", { n: clipped.hidden })}
                      </button>
                    )}
                  </figure>
                );
              })}
              {data.figures.length > 0 && (
                <div>
                  <p className="text-xs font-medium">{t("Figure captions")}</p>
                  <ul className="mt-1 space-y-0.5 text-xs">
                    {data.figures.map((f, i) => (
                      <li key={i}>
                        <span className="font-medium">{f.label}</span> {f.caption} <span className="text-soft">· {t("page {n}", { n: f.page })}</span>
                      </li>
                    ))}
                  </ul>
                </div>
              )}
              {data.text && (
                <div className="flex flex-wrap items-center gap-3 text-xs">
                  <a href={paperStructureMarkdownUrl(paperId)} target="_blank" rel="noreferrer" className="rounded-md border border-line px-2 py-0.5 hover:border-accent">
                    {t("Open the text as Markdown")}
                  </a>
                  <button type="button" onClick={() => navigator.clipboard.writeText(data.text)} className="rounded-md border border-line px-2 py-0.5 hover:border-accent">
                    {t("Copy as Markdown")}
                  </button>
                </div>
              )}
              <p className="text-xs text-soft">{t("Checked on made-up two-column papers only. A table without ruling lines may be missed; check the numbers against the paper before relying on them.")}</p>
            </>
          )}
        </div>
      )}
    </div>
  );
}
