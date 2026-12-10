// What the Python and R sessions of a conversation hold, as the Variables tab shows it. Pure functions, tested in
// web/tests/kernel-variables.test.mts.

import type { KernelVariable, KernelVariables } from "./api.ts";

export type Language = "python" | "r";

export const LANGUAGE_LABEL: Record<Language, string> = { python: "Python", r: "R" };

/** The name of a code language as the page shows it: "r" is "R", "python" is "Python", anything else as it is. */
export function codeLanguageLabel(language: string): string {
  const l = language.trim().toLowerCase();
  if (l === "r") return "R";
  if (l === "python") return "Python";
  if (l === "bash" || l === "sh" || l === "shell") return "Bash";
  return language;
}

/** What to say when a session has no variables to list: it is not running, R is not installed, or it is running and empty. English source strings. */
export function emptyMessage(language: Language, data: KernelVariables): string {
  if (language === "r" && !data.r_available) return "R is not installed on this computer, so there is no R session.";
  if (!data.running[language]) {
    return language === "r"
      ? "No R session is running in this conversation yet. It starts when the agent first runs R code."
      : "No Python session is running in this conversation. It starts when the agent first runs Python code, and ends after 30 idle minutes or after a step times out.";
  }
  return "The session is running and holds no variables yet.";
}

/** Variables with the long ones kept readable: names sorted, the type and size as the session reports them. */
export function sortedRows(rows: KernelVariable[]): KernelVariable[] {
  return [...rows].sort((a, b) => a.name.localeCompare(b.name));
}

/** A size written the way the session reports it, or a dash for a variable with none (a number, for example). */
export function sizeText(v: KernelVariable): string {
  return v.size ? v.size : "—";
}

/** How many variables the two sessions hold together. */
export function total(data: KernelVariables): number {
  return data.python.length + data.r.length;
}
