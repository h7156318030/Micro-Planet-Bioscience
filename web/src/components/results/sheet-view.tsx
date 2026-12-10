"use client";

import { useEffect, useRef, useState } from "react";
import { getSheet, type SheetPage } from "@/lib/api";
import { useI18n } from "@/lib/i18n";
import { cellStyle, cellText, columnName, mergeSpans } from "@/lib/sheet-grid";

const ZOOMS = [0.75, 0.9, 1, 1.15, 1.3, 1.5];
const button = "rounded-md border border-line bg-card px-2 py-1 text-xs hover:border-accent disabled:opacity-40";

/** A spreadsheet read as a grid: sheet tabs below, the column letters and row numbers kept in sight, the first row held on request, zoom, a search over the whole sheet. */
export function SheetView({ path, fill = false }: { path: string; fill?: boolean }) {
  const { t } = useI18n();
  const [ask, setAsk] = useState({ sheet: "", start: 0, query: "" });
  const [state, setState] = useState<{ key: string; page?: SheetPage; error?: string } | null>(null);
  const [zoom, setZoom] = useState(1);
  const [hold, setHold] = useState(true);
  const [draft, setDraft] = useState("");
  const [hit, setHit] = useState(0);
  const grid = useRef<HTMLDivElement>(null);
  const key = `${path}|${ask.sheet}|${ask.start}|${ask.query}`;

  useEffect(() => {
    let alive = true;
    getSheet(path, ask.sheet, ask.start, ask.query)
      .then((page) => alive && setState({ key, page }))
      .catch((e) => alive && setState({ key, error: e instanceof Error ? e.message : String(e) }));
    return () => {
      alive = false;
    };
  }, [path, ask.sheet, ask.start, ask.query, key]);

  const page = state?.page;
  const hits = page && ask.query ? page.hits : [];
  const target = hits[hit];

  // A found cell is brought into view; when it is on another page of rows, that page is read first.
  useEffect(() => {
    if (!target || !page) return;
    const [r, c] = target;
    if (r < page.start || r >= page.start + page.rows.length) return;
    grid.current?.querySelector(`[data-cell="${r}:${c}"]`)?.scrollIntoView({ block: "center", inline: "center" });
  }, [target, page]);

  const goTo = (index: number) => {
    if (!hits.length || !page) return;
    const next = (index + hits.length) % hits.length;
    setHit(next);
    const row = hits[next][0];
    if (row < page.start || row >= page.start + page.rows.length) setAsk((a) => ({ ...a, start: Math.floor(row / page.page_rows) * page.page_rows }));
  };

  if (state?.error) return <p className="p-4 text-sm text-warn">{state.error}</p>;
  if (!page) return <p className="p-6 text-sm text-soft">{t("Loading…")}</p>;
  const spans = mergeSpans(page.merges, page.start, page.rows.length);
  const columns = Math.max(page.total_cols, 1);
  const loading = state?.key !== key;

  return (
    <div className={`flex min-h-0 flex-col gap-2 ${fill ? "h-full" : "h-[75vh]"}`}>
      <div className="flex flex-wrap items-center gap-2 text-xs">
        <form
          className="flex items-center gap-1"
          onSubmit={(e) => {
            e.preventDefault();
            if (draft.trim() === ask.query) goTo(hit + 1);
            else {
              setHit(0);
              setAsk((a) => ({ ...a, query: draft.trim() }));
            }
          }}
        >
          <input type="search" value={draft} onChange={(e) => setDraft(e.target.value)} placeholder={t("Find in this sheet")} aria-label={t("Find in this sheet")} className="w-44 rounded-md border border-line bg-paper px-2 py-1 outline-none focus:border-accent" />
          <button type="submit" className={button}>{t("Find")}</button>
          {ask.query && !loading && (
            <>
              <span className="text-soft">{hits.length ? `${hit + 1} / ${hits.length}` : t("Not found")}</span>
              <button type="button" className={button} disabled={!hits.length} onClick={() => goTo(hit - 1)} aria-label={t("Previous")}>↑</button>
              <button type="button" className={button} disabled={!hits.length} onClick={() => goTo(hit + 1)} aria-label={t("Next")}>↓</button>
            </>
          )}
        </form>
        <label className="flex items-center gap-1">
          <input type="checkbox" checked={hold} onChange={(e) => setHold(e.target.checked)} />
          {t("Hold the first row")}
        </label>
        <select value={zoom} onChange={(e) => setZoom(Number(e.target.value))} aria-label={t("Zoom")} className="rounded-md border border-line bg-paper px-1.5 py-1">
          {ZOOMS.map((z) => (
            <option key={z} value={z}>
              {Math.round(z * 100)}%
            </option>
          ))}
        </select>
        <span className="ml-auto text-soft">
          {t("Rows {from}–{to} of {total}", { from: page.total_rows ? page.start + 1 : 0, to: page.start + page.rows.length, total: page.total_rows })}
        </span>
        {page.total_rows > page.page_rows && (
          <>
            <button type="button" className={button} disabled={page.start === 0 || loading} onClick={() => setAsk((a) => ({ ...a, start: Math.max(0, page.start - page.page_rows) }))}>
              {t("Previous rows")}
            </button>
            <button type="button" className={button} disabled={page.start + page.rows.length >= page.total_rows || loading} onClick={() => setAsk((a) => ({ ...a, start: page.start + page.page_rows }))}>
              {t("Next rows")}
            </button>
          </>
        )}
      </div>
      <div ref={grid} className={`min-h-0 flex-1 overflow-auto rounded-md border border-line bg-white text-black ${loading ? "opacity-60" : ""}`}>
        <table className="border-separate border-spacing-0" style={{ fontSize: `${13 * zoom}px`, tableLayout: "fixed", width: "max-content" }}>
          <colgroup>
            <col style={{ width: 52 * zoom }} />
            {Array.from({ length: columns }, (_, c) => (
              <col key={c} style={{ width: (page.widths[c] ?? 96) * zoom }} />
            ))}
          </colgroup>
          <thead>
            <tr>
              <th className="sticky left-0 top-0 z-30 border-b border-r border-neutral-300 bg-neutral-100" />
              {Array.from({ length: columns }, (_, c) => (
                <th key={c} className="sticky top-0 z-20 border-b border-r border-neutral-300 bg-neutral-100 px-1 py-0.5 text-center font-normal text-neutral-500">
                  {columnName(c)}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {page.rows.map((row, i) => {
              const r = page.start + i;
              const held = hold && r === 0;
              return (
                <tr key={r}>
                  <th className={`sticky left-0 border-b border-r border-neutral-300 bg-neutral-100 px-1 text-right font-normal text-neutral-500 ${held ? "z-20" : "z-10"}`} style={held ? { top: 22 * zoom } : undefined}>
                    {r + 1}
                  </th>
                  {Array.from({ length: columns }, (_, c) => {
                    const span = spans.get(`${r}:${c}`);
                    if (span === "covered") return null;
                    const cell = row[c];
                    const look = cellStyle(cell, page.styles);
                    const found = target && target[0] === r && target[1] === c;
                    return (
                      <td
                        key={c}
                        data-cell={`${r}:${c}`}
                        rowSpan={span ? span.rows : undefined}
                        colSpan={span ? span.cols : undefined}
                        title={cellText(cell).length > 40 ? cellText(cell) : undefined}
                        className={`overflow-hidden border-b border-r border-neutral-200 px-1.5 py-0.5 align-top ${look?.w ? "whitespace-pre-wrap break-words" : "text-ellipsis whitespace-nowrap"} ${held ? "sticky z-10 bg-white" : ""} ${found ? "outline outline-2 -outline-offset-2 outline-orange-500" : ""}`}
                        style={{
                          fontWeight: look?.b ? 600 : undefined,
                          fontStyle: look?.i ? "italic" : undefined,
                          textAlign: look?.a === "c" ? "center" : look?.a === "r" ? "right" : undefined,
                          background: look?.bg,
                          color: look?.fc,
                          top: held ? 22 * zoom : undefined,
                        }}
                      >
                        {cellText(cell)}
                      </td>
                    );
                  })}
                </tr>
              );
            })}
          </tbody>
        </table>
        {page.total_rows === 0 && <p className="p-4 text-sm text-neutral-500">{t("This sheet is empty.")}</p>}
      </div>
      {page.sheets.length > 1 && (
        <div role="tablist" aria-label={t("Sheets")} className="flex shrink-0 gap-1 overflow-x-auto text-xs">
          {page.sheets.map((s) => (
            <button
              key={s.name}
              type="button"
              role="tab"
              aria-selected={s.name === page.sheet}
              onClick={() => {
                setHit(0);
                setDraft("");
                setAsk({ sheet: s.name, start: 0, query: "" });
              }}
              className={`shrink-0 rounded-b-md border border-line px-2.5 py-1 ${s.name === page.sheet ? "bg-card font-medium" : "text-soft hover:text-ink"} ${s.hidden ? "italic" : ""}`}
            >
              {s.name}
              {s.hidden ? ` (${t("hidden")})` : ""}
            </button>
          ))}
        </div>
      )}
    </div>
  );
}
