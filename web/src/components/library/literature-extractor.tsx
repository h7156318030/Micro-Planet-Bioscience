"use client";

import { useEffect, useState } from "react";
import {
  applyWorldModel,
  downloadExtractedDataset,
  getExtractorPresets,
  listPapers,
  runLiteratureExtractor,
  type ExtractedRow,
  type ExtractorColumn,
  type ExtractorPreset,
  type SavedPaper,
} from "@/lib/api";
import { useI18n } from "@/lib/i18n";

/** Batch Structured Literature Dataset Extractor with verbatim provenance quotes and Excel/CSV export. */
export function LiteratureExtractor({ projectId = "quick" }: { projectId?: string }) {
  const { t } = useI18n();
  const [presets, setPresets] = useState<ExtractorPreset[]>([]);
  const [presetId, setPresetId] = useState<string>("drug_target");
  const [columns, setColumns] = useState<ExtractorColumn[]>([]);
  const [newColLabel, setNewColLabel] = useState("");
  const [papers, setPapers] = useState<SavedPaper[]>([]);
  const [selectedIds, setSelectedIds] = useState<Set<string>>(new Set());
  const [pastedText, setPastedText] = useState("");
  const [useLlm, setUseLlm] = useState(false);
  const [rows, setRows] = useState<ExtractedRow[]>([]);
  const [resultCols, setResultCols] = useState<ExtractorColumn[]>([]);
  const [activeQuote, setActiveQuote] = useState<{ source: string; field: string; quote: string } | null>(null);
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    getExtractorPresets()
      .then((res) => {
        setPresets(res.presets);
        if (res.presets.length > 0) {
          setPresetId(res.presets[0].id);
          setColumns(res.presets[0].columns);
        }
      })
      .catch((e) => setError(e instanceof Error ? e.message : String(e)));
    listPapers()
      .then((res) => setPapers((res.papers ?? []).slice(0, 80)))
      .catch(() => setPapers([]));
  }, []);

  const pickPreset = (id: string) => {
    setPresetId(id);
    const found = presets.find((p) => p.id === id);
    if (found) setColumns(found.columns);
  };

  const togglePaper = (id: string) => {
    setSelectedIds((prev) => {
      const next = new Set(prev);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  };

  const run = async () => {
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      const docs = pastedText
        .split(/\n\s*---\s*\n/)
        .map((chunk, i) => chunk.trim())
        .filter(Boolean)
        .map((chunk, i) => {
          const firstLine = chunk.split(/\r?\n/)[0].slice(0, 140);
          return { source_id: `pasted_${i + 1}`, title: firstLine, text: chunk };
        });
      const res = await runLiteratureExtractor({
        paper_ids: Array.from(selectedIds),
        documents: docs,
        columns,
        use_llm: useLlm,
      });
      setResultCols(res.columns);
      setRows(res.rows);
      setNotice(t("Extracted {n} structured rows with evidence quotes.", { n: res.count }));
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  };

  const pushToWorldModel = async () => {
    if (!rows.length) return;
    setBusy(true);
    setError(null);
    try {
      const findings = rows
        .map((r) => {
          const vals = resultCols
            .map((c) => {
              const v = r.cells[c.key]?.value;
              return v && v !== "—" ? `${c.label}: ${v}` : "";
            })
            .filter(Boolean);
          return vals.length
            ? { claim: `${r.title} — ${vals.join("; ")}`.slice(0, 800), sources: [r.source_id], verified: true }
            : null;
        })
        .filter((x): x is { claim: string; sources: string[]; verified: boolean } => x !== null);
      if (!findings.length) {
        setNotice(t("No verified findings to import."));
        return;
      }
      const saved = await applyWorldModel(projectId || "quick", { findings, note: "literature_extractor" });
      setNotice(t("Merged {n} findings into Research Model (v{v}).", { n: findings.length, v: saved.version }));
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="space-y-4">
      <div className="rounded-xl border border-line bg-card p-4">
        <h2 className="font-serif text-xl font-semibold">{t("Structured Literature Dataset Extractor")}</h2>
        <p className="mt-1 text-xs text-soft">
          {t("Extract standardized tables across multiple papers with verbatim evidence quotes. Export directly to Excel (.xlsx), CSV, or your Project Research Model.")}
        </p>

        {/* Schema presets & custom columns */}
        <div className="mt-4 flex flex-wrap items-center gap-2">
          <span className="text-xs font-medium text-soft">{t("Schema preset")}:</span>
          {presets.map((p) => (
            <button
              key={p.id}
              type="button"
              onClick={() => pickPreset(p.id)}
              className={`rounded-md border px-2.5 py-1 text-xs ${presetId === p.id ? "border-accent bg-accent-soft text-ink font-medium" : "border-line bg-paper text-soft hover:text-ink"}`}
            >
              {t(p.title)}
            </button>
          ))}
        </div>

        <div className="mt-3 flex flex-wrap items-center gap-1.5">
          {columns.map((c) => (
            <span key={c.key} className="inline-flex items-center gap-1 rounded-full border border-line bg-paper px-2.5 py-0.5 text-xs">
              {t(c.label)}
              <button
                type="button"
                aria-label={t("Remove")}
                onClick={() => setColumns((cols) => cols.filter((x) => x.key !== c.key))}
                className="text-soft hover:text-warn"
              >
                ×
              </button>
            </span>
          ))}
          <form
            className="inline-flex items-center gap-1"
            onSubmit={(e) => {
              e.preventDefault();
              const label = newColLabel.trim();
              if (!label) return;
              const key = label.toLowerCase().replace(/[^a-z0-9]+/g, "_").replace(/^_|_$/g, "") || `col_${columns.length + 1}`;
              setColumns((cols) => [...cols, { key, label, hint: label }]);
              setNewColLabel("");
            }}
          >
            <input
              value={newColLabel}
              onChange={(e) => setNewColLabel(e.target.value)}
              placeholder={t("+ Add column")}
              className="w-32 rounded-md border border-line bg-paper px-2 py-0.5 text-xs focus:border-accent focus:outline-none"
            />
          </form>
        </div>

        {/* Source selection */}
        <div className="mt-4 grid gap-4 md:grid-cols-2">
          <div>
            <div className="flex items-center justify-between">
              <p className="text-xs font-medium">{t("Select papers from library")} ({selectedIds.size}/{papers.length})</p>
              {papers.length > 0 && (
                <button
                  type="button"
                  onClick={() =>
                    setSelectedIds(selectedIds.size === papers.length ? new Set() : new Set(papers.map((p) => p.id)))
                  }
                  className="text-xs text-accent hover:underline"
                >
                  {selectedIds.size === papers.length ? t("Clear all") : t("Select all")}
                </button>
              )}
            </div>
            <div className="mt-1.5 max-h-44 overflow-y-auto rounded-lg border border-line bg-paper p-2 text-xs">
              {papers.length === 0 ? (
                <p className="py-4 text-center text-soft">{t("No papers in library yet. You can paste abstracts on the right.")}</p>
              ) : (
                <ul className="space-y-1">
                  {papers.map((p) => (
                    <li key={p.id}>
                      <label className="flex cursor-pointer items-start gap-2 rounded p-1 hover:bg-card">
                        <input type="checkbox" checked={selectedIds.has(p.id)} onChange={() => togglePaper(p.id)} className="mt-0.5" />
                        <span className="line-clamp-1">{p.title || p.id}</span>
                      </label>
                    </li>
                  ))}
                </ul>
              )}
            </div>
          </div>

          <div>
            <p className="text-xs font-medium">{t("Or paste abstracts / excerpts (separate multiple papers with ---)")}</p>
            <textarea
              rows={6}
              value={pastedText}
              onChange={(e) => setPastedText(e.target.value)}
              placeholder={t("Paste one or more paper abstracts or results sections here…")}
              className="mt-1.5 w-full rounded-lg border border-line bg-paper p-2 text-xs focus:border-accent focus:outline-none"
            />
          </div>
        </div>

        <div className="mt-3 flex flex-wrap items-center justify-between gap-2">
          <label className="flex cursor-pointer items-center gap-2 text-xs text-soft">
            <input type="checkbox" checked={useLlm} onChange={(e) => setUseLlm(e.target.checked)} />
            {t("Use active LLM for deep extraction (slower; unchecked uses fast local deterministic rules)")}
          </label>
          <button
            type="button"
            disabled={busy || (selectedIds.size === 0 && !pastedText.trim())}
            onClick={() => void run()}
            className="rounded-lg bg-accent px-4 py-1.5 text-xs font-medium text-white dark:text-black disabled:opacity-40"
          >
            {busy ? t("Extracting…") : t("Extract structured table")}
          </button>
        </div>

        {notice && <p className="mt-2 text-xs text-accent">{notice}</p>}
        {error && <p className="mt-2 text-xs text-warn">{error}</p>}
      </div>

      {rows.length > 0 && (
        <div className="rounded-xl border border-line bg-card p-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h3 className="text-sm font-semibold">{t("Extracted dataset")} ({rows.length})</h3>
            <div className="flex flex-wrap gap-2">
              <button
                type="button"
                onClick={() => void downloadExtractedDataset("xlsx", resultCols, rows)}
                className="rounded-md border border-line bg-paper px-2.5 py-1 text-xs hover:bg-paper-2"
              >
                {t("Export Excel (.xlsx)")}
              </button>
              <button
                type="button"
                onClick={() => void downloadExtractedDataset("csv", resultCols, rows)}
                className="rounded-md border border-line bg-paper px-2.5 py-1 text-xs hover:bg-paper-2"
              >
                {t("Export CSV")}
              </button>
              <button
                type="button"
                disabled={busy}
                onClick={() => void pushToWorldModel()}
                className="rounded-md bg-accent px-2.5 py-1 text-xs text-white dark:text-black disabled:opacity-50"
              >
                + {t("Add to Research Model")}
              </button>
            </div>
          </div>

          <div className="mt-3 overflow-x-auto">
            <table className="w-full border-collapse text-left text-xs">
              <thead>
                <tr className="border-b border-line bg-paper">
                  <th className="p-2 font-medium">{t("Source")}</th>
                  {resultCols.map((c) => (
                    <th key={c.key} className="p-2 font-medium">{t(c.label)}</th>
                  ))}
                </tr>
              </thead>
              <tbody className="divide-y divide-line">
                {rows.map((r, i) => (
                  <tr key={`${r.source_id}-${i}`} className="hover:bg-paper/60">
                    <td className="max-w-48 p-2 align-top">
                      <p className="font-mono text-[11px] text-accent">{r.source_id}</p>
                      <p className="line-clamp-2 text-[11px] text-soft">{r.title}</p>
                    </td>
                    {resultCols.map((c) => {
                      const cell = r.cells[c.key];
                      const hasQuote = Boolean(cell?.quote);
                      return (
                        <td key={c.key} className="max-w-56 p-2 align-top">
                          <button
                            type="button"
                            disabled={!hasQuote}
                            onClick={() => hasQuote && setActiveQuote({ source: r.source_id, field: c.label, quote: cell.quote })}
                            className={`text-left ${hasQuote ? "cursor-pointer hover:text-accent hover:underline" : "text-soft"}`}
                            title={hasQuote ? t("Click to inspect verbatim evidence quote") : undefined}
                          >
                            {cell?.value || "—"}
                          </button>
                        </td>
                      );
                    })}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          {activeQuote && (
            <div className="mt-3 rounded-lg border border-accent/40 bg-paper p-3 text-xs">
              <div className="flex items-center justify-between gap-2">
                <span className="font-semibold">
                  {t("Verbatim evidence quote")} — {activeQuote.source} · {t(activeQuote.field)}
                </span>
                <button type="button" onClick={() => setActiveQuote(null)} className="text-soft hover:text-ink">
                  ✕
                </button>
              </div>
              <p className="mt-1 italic text-soft">“{activeQuote.quote}”</p>
            </div>
          )}
        </div>
      )}
    </div>
  );
}
