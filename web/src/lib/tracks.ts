/** The reading of genome track files (2026-11-13): BED, bedGraph and narrowPeak, as plain functions so they can be tested without the page.
 *  The drawing is in components/results/tracks.tsx. */

export const TRACK_MAX_ROWS = 50000; // rows read from one file

export type Interval = { chrom: string; start: number; end: number; name: string; value: number | null; strand: string };

/** The rows of a track file. Header lines (track, browser, #) are skipped; a row without numeric coordinates, or a bedGraph row
 *  without a value, is counted as skipped. `ext` is the file extension: bedgraph, narrowpeak, or bed for anything else. */
export function parseTrack(text: string, ext: string): { rows: Interval[]; skipped: number; capped: boolean } {
  const rows: Interval[] = [];
  let skipped = 0;
  let capped = false;
  for (const line of text.split(/\r?\n/)) {
    if (!line.trim() || /^(#|track\b|browser\b)/.test(line)) continue;
    if (rows.length >= TRACK_MAX_ROWS) {
      capped = true;
      break;
    }
    const cols = line.includes("\t") ? line.split("\t") : line.trim().split(/\s+/);
    const start = Number(cols[1]);
    const end = Number(cols[2]);
    if (!cols[0] || !Number.isFinite(start) || !Number.isFinite(end) || end < start) {
      skipped++;
      continue;
    }
    if (ext === "bedgraph") {
      const value = Number(cols[3]);
      if (!Number.isFinite(value)) {
        skipped++;
        continue;
      }
      rows.push({ chrom: cols[0], start, end, name: "", value, strand: "." });
    } else if (ext === "narrowpeak") {
      const signal = Number(cols[6]); // signalValue, the column a peak is ranked by
      rows.push({ chrom: cols[0], start, end, name: cols[3] ?? "", value: Number.isFinite(signal) ? signal : null, strand: "." });
    } else {
      rows.push({ chrom: cols[0], start, end, name: cols[3] ?? "", value: null, strand: cols[5] ?? "." });
    }
  }
  return { rows, skipped, capped };
}

/** The lane of each interval (rows sorted by start): the first lane that is free at its start, so overlaps do not draw on each other.
 *  Past `maxLanes` the last lane is shared. */
export function laneOf(rows: Interval[], maxLanes = 12): number[] {
  const ends: number[] = [];
  return rows.map((r) => {
    const free = ends.findIndex((e) => e <= r.start);
    const lane = free !== -1 ? free : ends.length < maxLanes ? ends.length : maxLanes - 1;
    ends[lane] = r.end;
    return lane;
  });
}
