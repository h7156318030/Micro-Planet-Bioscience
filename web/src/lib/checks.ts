// The checks the app makes on a finished answer (identifiers that must exist, statistics that must agree, methods that must be
// disclosed, files that must hold what was said), as the page shows them. Pure functions, tested in web/tests/checks.test.mts.
//
// The server sends each problem as one sentence. The sentence starts the same way for each kind, so the page can group them without
// the server having to tag every line.

import type { AnswerChecks, CheckedCounts, DeliveryProblem } from "./api.ts";

export type ProblemKind = "identifier" | "statistic" | "methods" | "file";

export type Problem = { kind: ProblemKind; text: string; file?: string };

/** The label shown on each kind of problem (English source strings, translated on the page). */
export const KIND_LABEL: Record<ProblemKind, string> = {
  identifier: "Cited identifier",
  statistic: "Statistic",
  methods: "Methods",
  file: "File",
};

/** Which kind a server sentence is. "Methods:" sentences say so; DOI and PMID sentences name the identifier; the rest reports a statistic. */
export function classify(sentence: string): ProblemKind {
  const s = sentence.trim();
  if (/^Methods:/i.test(s)) return "methods";
  if (/^(DOI|PMID)\b/.test(s)) return "identifier";
  return "statistic";
}

/** The problems of a notice or of an answer's checks as one list: sentences are classified, file problems keep their file name. */
export function problemList(items: (string | DeliveryProblem)[] | undefined): Problem[] {
  return (items ?? []).map((p) => {
    if (typeof p === "string") {
      const kind = classify(p);
      return { kind, text: kind === "methods" ? p.replace(/^Methods:\s*/i, "") : p };
    }
    return { kind: "file" as const, text: p.problem, file: p.file };
  });
}

/** Both lists of an answer's unresolved checks, in the order the page shows them: files first, then what was cited, computed and disclosed. */
export function answerProblems(checks: AnswerChecks | undefined): Problem[] {
  if (!checks) return [];
  const order: ProblemKind[] = ["file", "identifier", "statistic", "methods"];
  const all = [...problemList(checks.delivery), ...problemList(checks.verification)];
  return order.flatMap((k) => all.filter((p) => p.kind === k));
}

// The server also appends these notes to the answer text (for readers that do not know the structured field: other apps, replays,
// messages to a phone). When the page shows the structured list, the notes are cut from the text so they are not shown twice.
const NOTE_MARKERS = ["\n\nVerification found problems that were not resolved", "\n\nDelivery check failed:", "\n\nWorth a second look:"];

/** The answer text without the notes the checks appended at its end, and those notes. Nothing is cut when no marker is found. */
export function splitAnswerNotes(text: string): { body: string; notes: string } {
  const cuts = NOTE_MARKERS.map((m) => text.indexOf(m)).filter((i) => i >= 0);
  if (cuts.length === 0) return { body: text, notes: "" };
  const at = Math.min(...cuts);
  return { body: text.slice(0, at), notes: text.slice(at).trim() };
}

/** A phrase about how much was looked at: an English source string with {name} holes and the numbers for them (the page translates the string). */
export type CheckedPart = { key: string; vars: Record<string, number> };

/** What was looked at, so "no problem found" is not read as "everything was confirmed". Empty when nothing was checked. */
export function checkedParts(checked: CheckedCounts | undefined): CheckedPart[] {
  if (!checked) return [];
  const parts: CheckedPart[] = [];
  const ids = checked.identifiers ?? 0;
  const unchecked = checked.unchecked ?? 0;
  if (ids > 0 && unchecked > 0) parts.push({ key: "{n} cited identifiers looked up, {unchecked} could not be reached", vars: { n: ids, unchecked } });
  else if (ids > 0) parts.push({ key: "{n} cited identifiers looked up", vars: { n: ids } });
  if ((checked.statistics ?? 0) > 0) parts.push({ key: "{n} reported statistics recomputed", vars: { n: checked.statistics ?? 0 } });
  if ((checked.methods ?? 0) > 0) parts.push({ key: "{n} statistical methods found in the code", vars: { n: checked.methods ?? 0 } });
  return parts;
}

/** The same as one English line (for tests and for places that do not translate). */
export function checkedLine(checked: CheckedCounts | undefined): string {
  return checkedParts(checked)
    .map((p) => p.key.replace(/\{(\w+)\}/g, (_, k: string) => String(p.vars[k])))
    .join("; ");
}

/** The grouped problems, for a header count: how many of each kind. */
export function countsByKind(problems: Problem[]): Partial<Record<ProblemKind, number>> {
  const out: Partial<Record<ProblemKind, number>> = {};
  for (const p of problems) out[p.kind] = (out[p.kind] ?? 0) + 1;
  return out;
}
