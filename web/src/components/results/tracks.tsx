"use client";

import { useMemo, useState } from "react";
import { type Artifact } from "@/lib/api";
import { useFileText } from "@/components/results/viewers";
import { TRACK_MAX_ROWS, laneOf, parseTrack } from "@/lib/tracks";
import { useI18n } from "@/lib/i18n";

/** Genome tracks (2026-11-13, the second part of the native renderers): BED, bedGraph and narrowPeak files drawn along their
 *  chromosomes. Pick a chromosome and zoom with the coordinates. Intervals are drawn in lanes, so overlapping ones stay apart; a
 *  bedGraph value is drawn as a bar. The raw text stays one click away in the preview. */

export const TRACK_EXTS = ["bed", "bedgraph", "narrowpeak"];
const MAX_DRAW = 4000; // intervals drawn in one window
const WIDTH = 1000; // drawing width in units (the SVG scales to the panel)
const LANE = 18; // height of one lane of intervals
const BAR_HEIGHT = 140; // height of a bedGraph chart

const fmt = (n: number) => Math.round(n).toLocaleString("en-US");

export function TrackView({ file }: { file: Artifact }) {
  const { t } = useI18n();
  const got = useFileText(file.path);
  const ext = file.name.slice(file.name.lastIndexOf(".") + 1).toLowerCase();
  const parsed = useMemo(() => (got && !got.error ? parseTrack(got.text ?? "", ext) : null), [got, ext]);

  // chromosomes, the most crowded first; the first one is shown until another is picked
  const chroms = useMemo(() => {
    const count = new Map<string, number>();
    for (const r of parsed?.rows ?? []) count.set(r.chrom, (count.get(r.chrom) ?? 0) + 1);
    return [...count.entries()].sort((a, b) => b[1] - a[1]);
  }, [parsed]);
  const [picked, setPicked] = useState<string | null>(null);
  const [zoom, setZoom] = useState<{ chrom: string; from: number; to: number } | null>(null);
  const chrom = picked ?? chroms[0]?.[0] ?? "";

  const span = useMemo(() => {
    let from = Infinity;
    let to = -Infinity;
    for (const r of parsed?.rows ?? []) {
      if (r.chrom !== chrom) continue;
      if (r.start < from) from = r.start;
      if (r.end > to) to = r.end;
    }
    return Number.isFinite(from) ? { from, to } : { from: 0, to: 1 };
  }, [parsed, chrom]);
  const win = zoom && zoom.chrom === chrom ? zoom : { chrom, ...span };
  const range = Math.max(1, win.to - win.from);
  const x = (pos: number) => ((pos - win.from) / range) * WIDTH;

  const shown = useMemo(
    () =>
      (parsed?.rows ?? [])
        .filter((r) => r.chrom === win.chrom && r.end > win.from && r.start < win.to)
        .sort((a, b) => a.start - b.start),
    [parsed, win.chrom, win.from, win.to],
  );
  const drawn = shown.slice(0, MAX_DRAW);
  const lanes = useMemo(() => laneOf(drawn), [drawn]);
  const laneCount = lanes.length ? Math.max(...lanes) + 1 : 1;
  const maxValue = Math.max(1, ...drawn.map((r) => r.value ?? 0));

  if (!got) return <p className="p-4 text-sm text-soft">{t("Loading…")}</p>;
  if (got.error) return <p className="p-4 text-sm text-warn">{got.error}</p>;
  if (!parsed || !parsed.rows.length) return <p className="p-4 text-sm text-soft">{t("No intervals found in this file.")}</p>;

  const isBars = ext === "bedgraph";
  const height = isBars ? BAR_HEIGHT + 24 : laneCount * LANE + 24;

  return (
    <div className="space-y-3 p-4">
      <div className="flex flex-wrap items-center gap-2 text-xs text-soft">
        <label className="flex items-center gap-1">
          {t("Chromosome")}
          <select
            value={chrom}
            onChange={(e) => {
              setPicked(e.target.value);
              setZoom(null);
            }}
            className="rounded-md border border-line bg-card px-1.5 py-0.5 text-xs outline-none focus:border-accent"
          >
            {chroms.map(([c, n]) => (
              <option key={c} value={c}>
                {c} ({n})
              </option>
            ))}
          </select>
        </label>
        <label className="flex items-center gap-1">
          {t("From")}
          <input
            type="number"
            value={Math.round(win.from)}
            onChange={(e) => {
              const v = Number(e.target.value);
              if (Number.isFinite(v)) setZoom({ chrom, from: v, to: win.to });
            }}
            className="w-28 rounded-md border border-line bg-card px-1.5 py-0.5 text-xs outline-none focus:border-accent"
          />
        </label>
        <label className="flex items-center gap-1">
          {t("To")}
          <input
            type="number"
            value={Math.round(win.to)}
            onChange={(e) => {
              const v = Number(e.target.value);
              if (Number.isFinite(v)) setZoom({ chrom, from: win.from, to: v });
            }}
            className="w-28 rounded-md border border-line bg-card px-1.5 py-0.5 text-xs outline-none focus:border-accent"
          />
        </label>
        <button type="button" onClick={() => setZoom(null)} className="hover:text-accent">
          {t("Whole chromosome")}
        </button>
      </div>

      <svg viewBox={`0 0 ${WIDTH} ${height}`} className="w-full rounded-md border border-line bg-panel" role="img" aria-label={file.name}>
        <line x1={0} y1={height - 22} x2={WIDTH} y2={height - 22} stroke="currentColor" strokeOpacity={0.25} />
        {isBars
          ? drawn.map((r, i) => {
              const v = Math.max(0, r.value ?? 0);
              const h = (v / maxValue) * BAR_HEIGHT;
              const x1 = x(r.start);
              return (
                <rect key={i} x={x1} y={BAR_HEIGHT - h} width={Math.max(1, x(r.end) - x1)} height={h} className="fill-accent">
                  <title>{`${r.chrom}:${fmt(r.start)}-${fmt(r.end)}  ${r.value}`}</title>
                </rect>
              );
            })
          : drawn.map((r, i) => {
              const x1 = x(r.start);
              const w = Math.max(1.5, x(r.end) - x1);
              const y = lanes[i] * LANE + 4;
              return (
                <g key={i}>
                  <rect x={x1} y={y} width={w} height={12} rx={2} className={r.strand === "-" ? "fill-warn" : "fill-accent"} fillOpacity={0.85}>
                    <title>{`${r.chrom}:${fmt(r.start)}-${fmt(r.end)}${r.name ? `  ${r.name}` : ""}${r.value !== null ? `  ${r.value}` : ""}`}</title>
                  </rect>
                  {w > 60 && r.name && (
                    <text x={x1 + 3} y={y + 9} fontSize={9} className="fill-paper">
                      {r.name.slice(0, 24)}
                    </text>
                  )}
                </g>
              );
            })}
        <text x={2} y={height - 6} fontSize={11} fill="currentColor" fillOpacity={0.7}>
          {`${win.chrom}:${fmt(win.from)}`}
        </text>
        <text x={WIDTH - 2} y={height - 6} fontSize={11} fill="currentColor" fillOpacity={0.7} textAnchor="end">
          {fmt(win.to)}
        </text>
      </svg>

      <p className="text-xs text-soft">{t("{n} intervals in this window", { n: shown.length })}</p>
      {shown.length > MAX_DRAW && <p className="text-xs text-warn">{t("Showing the first {n} intervals; zoom in to see the rest.", { n: MAX_DRAW })}</p>}
      {parsed.skipped > 0 && <p className="text-xs text-warn">{t("{n} rows could not be read and were skipped.", { n: parsed.skipped })}</p>}
      {parsed.capped && <p className="text-xs text-warn">{t("The file has more rows than this view reads ({n}).", { n: TRACK_MAX_ROWS })}</p>}
    </div>
  );
}
