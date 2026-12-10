// The records of the risk review of code before it runs (Permissions → Review records). Pure functions, tested in web/tests/review-log.test.mts.

import type { ReviewEntry } from "./api.ts";

export type Outcome = "allowed" | "refused" | "declined";

/** What became of the step: let through (by a yes or by the full tier), refused outright (a system change, the network list, or nobody to ask), or declined by the person. */
export function outcomeOf(verdict: string): Outcome {
  const v = verdict.trim().toLowerCase();
  if (v.startsWith("allow")) return "allowed";
  if (v.startsWith("refused")) return "refused";
  return "declined";
}

/** The reason in brackets after the verdict, such as "full tier" or "network allowlist", or "". */
export function verdictNote(verdict: string): string {
  const m = /\(([^)]+)\)/.exec(verdict);
  return m ? m[1] : "";
}

/** One short line of what was found: the first finding with its line number. Empty when nothing was listed. */
export function firstFinding(e: Pick<ReviewEntry, "findings">): string {
  const f = e.findings[0];
  if (!f) return "";
  return `${f.line > 0 ? `line ${f.line}: ` : ""}${f.detail}`;
}

export function counts(entries: ReviewEntry[]): Record<Outcome, number> {
  const out: Record<Outcome, number> = { allowed: 0, refused: 0, declined: 0 };
  for (const e of entries) out[outcomeOf(e.verdict)] += 1;
  return out;
}

export function filtered(entries: ReviewEntry[], outcome: Outcome | "all"): ReviewEntry[] {
  return outcome === "all" ? entries : entries.filter((e) => outcomeOf(e.verdict) === outcome);
}
