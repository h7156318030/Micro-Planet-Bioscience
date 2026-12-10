// The tool catalogue on the Agent page. Pure functions, tested in web/tests/tool-catalog.test.mts.

import type { ToolSchema } from "./api.ts";

/** What the status of a tool means on this computer, as English source strings. A status not listed is shown as it is. */
const STATUS_TEXT: Record<string, string> = {
  available: "Ready",
  conditional: "Needs a key or setup",
  restricted: "Not allowed here",
  "missing-deps": "A package is missing",
  "not-found": "The code is not installed",
};

export function statusLabel(status: string): string {
  return STATUS_TEXT[status] ?? status;
}

/** Whether the agent is offered this tool: the ones that cannot run on this machine are not. */
export function isUsable(status: string): boolean {
  return !["restricted", "missing-deps", "not-found"].some((b) => status.includes(b));
}

function typeText(t: unknown): string {
  return Array.isArray(t) ? t.join(" | ") : typeof t === "string" ? t : "";
}

export type ArgumentRow = { name: string; type: string; required: boolean; default: string };

/** The arguments of a tool as table rows: required ones first, then the rest in the order they were declared. */
export function argumentRows(schema: Pick<ToolSchema, "arguments">): ArgumentRow[] {
  const props = schema.arguments?.properties ?? {};
  const required = new Set(schema.arguments?.required ?? []);
  const rows = Object.entries(props).map(([name, p]) => {
    const type = typeText(p.type) || (p.anyOf ?? []).map((s) => typeText(s.type)).filter(Boolean).join(" | ") || "any";
    const d = p.default;
    return { name, type, required: required.has(name), default: d === undefined || d === null ? "" : typeof d === "string" ? d : JSON.stringify(d) };
  });
  return [...rows.filter((r) => r.required), ...rows.filter((r) => !r.required)];
}
