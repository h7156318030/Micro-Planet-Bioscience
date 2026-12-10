// Saved evaluation runs on the Usage page (Quality tab). Pure functions, tested in web/tests/eval-runs.test.mts.

import type { EvalMetric, EvalRun } from "./api.ts";

/** English source strings of the metrics, so the page can translate them. */
export const METRIC_LABELS: Record<string, string> = {
  finished: "Questions finished",
  with_errors: "Questions with errors",
  facts_rate: "Expected facts found",
  tool_hit_rate: "Expected tool used",
  source_rate: "Source cited",
  unsupported_ids_total: "Identifiers with no source",
  ungrounded_total: "Numbers with no source",
};

export function metricLabel(name: string): string {
  return METRIC_LABELS[name] ?? name;
}

const RATES = new Set(["facts_rate", "tool_hit_rate", "source_rate"]);

function plain(n: number): string {
  return String(Math.round(n * 1000) / 1000);
}

/** A rate as a percentage, a count as a number, and "—" for a value the run did not record. */
export function formatMetric(name: string, value: number | null | undefined): string {
  if (value === null || value === undefined || Number.isNaN(value)) return "—";
  return RATES.has(name) ? `${Math.round(value * 1000) / 10}%` : plain(value);
}

export function formatDelta(name: string, delta: number): string {
  if (delta === 0) return "0";
  const text = RATES.has(name) ? `${Math.round(Math.abs(delta) * 1000) / 10}%` : plain(Math.abs(delta));
  return `${delta > 0 ? "+" : "−"}${text}`;
}

/** The runs to set side by side when the page opens: the newest run as "after", and as "before" the next newest run that asked the same
 *  number of questions (a one-question run says nothing about a 34-question one), else simply the next newest. Runs come newest first. */
export function defaultPair(runs: EvalRun[]): { before: string; after: string } | null {
  if (runs.length < 2) return null;
  const after = runs[0];
  const before = runs.slice(1).find((r) => r.questions === after.questions) ?? runs[1];
  return { before: before.name, after: after.name };
}

/** True when two runs did not ask the same number of questions, so the totals are not comparable one to one. */
export function differentSize(runs: EvalRun[], before: string, after: string): boolean {
  const b = runs.find((r) => r.name === before);
  const a = runs.find((r) => r.name === after);
  return !!b && !!a && b.questions !== a.questions;
}

export function worseMetrics(metrics: EvalMetric[]): EvalMetric[] {
  return metrics.filter((m) => m.verdict === "worse");
}

/** The tone of a verdict, for colouring: worse is a warning, better is calm, same is plain. */
export function tone(verdict: EvalMetric["verdict"]): "warn" | "good" | "plain" {
  return verdict === "worse" ? "warn" : verdict === "better" ? "good" : "plain";
}
