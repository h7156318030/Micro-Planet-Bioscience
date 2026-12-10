// Genome track reading (src/lib/tracks.ts): BED, bedGraph and narrowPeak rows, header lines, and the lanes that keep overlaps apart.
import { test } from "node:test";
import assert from "node:assert/strict";
import { laneOf, parseTrack } from "../src/lib/tracks.ts";

test("BED rows keep chromosome, coordinates, name and strand; header lines are skipped", () => {
  const text = 'track name="x"\n#comment\nchr1\t1000\t1800\tpeakA\t500\t+\nchr1\t1500\t2600\tpeakB\t300\t-\n';
  const r = parseTrack(text, "bed");
  assert.equal(r.rows.length, 2);
  assert.deepEqual(r.rows[1], { chrom: "chr1", start: 1500, end: 2600, name: "peakB", value: null, strand: "-" });
  assert.equal(r.skipped, 0);
});

test("a row with a non-numeric coordinate is skipped and counted", () => {
  const r = parseTrack("chr2\tbad\t950\tbroken\t1\t+\nchr2\t200\t900\tok\t1\t+\n", "bed");
  assert.equal(r.rows.length, 1);
  assert.equal(r.skipped, 1);
});

test("bedGraph rows carry a value; a row whose value is not a number is skipped", () => {
  const r = parseTrack("chr1\t0\t500\t1.5\nchr1\t500\t1000\tNaN?\nchr1\t1000\t1500\t-1.0\n", "bedgraph");
  assert.deepEqual(r.rows.map((x) => x.value), [1.5, -1]);
  assert.equal(r.skipped, 1);
});

test("narrowPeak takes its name from column 4 and its signal from column 7", () => {
  const r = parseTrack("chr1\t100\t400\tpk1\t900\t.\t12.5\t3.1\t2.0\t150\n", "narrowpeak");
  assert.equal(r.rows[0].name, "pk1");
  assert.equal(r.rows[0].value, 12.5);
});

test("a file over the row limit is read up to the limit and says so", () => {
  const big = Array.from({ length: 50005 }, (_, i) => `chr1\t${i}\t${i + 10}`).join("\n");
  const r = parseTrack(big, "bed");
  assert.equal(r.rows.length, 50000);
  assert.equal(r.capped, true);
});

test("overlapping intervals go to different lanes; a lane is reused once it is free", () => {
  const rows = [
    { chrom: "c", start: 0, end: 100, name: "", value: null, strand: "." },
    { chrom: "c", start: 50, end: 150, name: "", value: null, strand: "." },
    { chrom: "c", start: 160, end: 200, name: "", value: null, strand: "." },
  ];
  assert.deepEqual(laneOf(rows), [0, 1, 0]);
});
