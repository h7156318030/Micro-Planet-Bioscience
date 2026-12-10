/** The classification service page (Settings → Classification service): what to say about its state and about each recorded decision. Pure, so web/tests can check it. */

export type ClassificationRow = {
  ts: number;
  purpose: string;
  model?: string;
  ms?: number;
  ok?: boolean;
  answers?: Record<string, unknown>;
  error?: string;
  decision?: string;
  source?: string;
};

export type ClassificationStatus = "needs-key" | "off" | "paused" | "active";

/** The one word for the service's state: no key, switched off, paused after repeated failures, or active. */
export function statusOf(s: { active: boolean; key_saved: boolean; key_from_env: boolean; enabled: boolean; stats?: { paused_seconds: number } }): ClassificationStatus {
  if (!s.key_saved && !s.key_from_env) return "needs-key";
  if (!s.enabled) return "off";
  if (s.stats && s.stats.paused_seconds > 0) return "paused";
  return s.active ? "active" : "off";
}

export const STATUS_TEXT: Record<ClassificationStatus, string> = {
  "needs-key": "Needs a key. Until then the built-in rules decide.",
  off: "Switched off. The built-in rules decide.",
  paused: "Paused after repeated failures. The built-in rules decide for now.",
  active: "Active.",
};

const SOURCE_TEXT: Record<string, string> = {
  jev: "The service decided",
  rules: "The rules decided",
  "rules-unsure": "The service was unsure, the rules decided",
  "rules-unreadable": "The answer could not be read, the rules decided",
  "rules-after-failure": "The service failed, the rules decided",
};

/** Who made a recorded decision, as an English source string (the page translates it). */
export function sourceText(source: string | undefined): string {
  return (source && SOURCE_TEXT[source]) || "The rules decided";
}

/** One recorded row as a short title and the numbers beside it. A decision row names the lane or the count; a call row says how long it took and what it was sure of. */
export function describeRow(row: ClassificationRow): { kind: "decision" | "call" | "failure"; title: string; detail: string } {
  if (row.decision !== undefined) {
    return { kind: "decision", title: row.decision, detail: sourceText(row.source) };
  }
  if (row.ok === false) {
    return { kind: "failure", title: row.purpose, detail: row.error || "failed" };
  }
  const bits: string[] = [];
  const a = row.answers ?? {};
  for (const [key, value] of Object.entries(a)) {
    if (typeof value === "number") bits.push(`${key} ${value.toFixed(2)}`);
    else if (value && typeof value === "object") {
      const v = value as { choice?: string | null; p?: number | null };
      if (v.choice) bits.push(`${key}: ${v.choice}${typeof v.p === "number" ? ` ${v.p.toFixed(2)}` : ""}`);
    }
  }
  if (typeof row.ms === "number") bits.unshift(`${row.ms} ms`);
  return { kind: "call", title: row.purpose, detail: bits.join(" · ") };
}
