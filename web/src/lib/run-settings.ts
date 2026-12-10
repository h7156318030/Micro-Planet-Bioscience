// The settings a task ran under (its recipe), as lines for the page. Pure functions, tested in web/tests/run-settings.test.mts.
// Labels and the words in `value` marked `translate` are English source strings; the page translates them.

import type { Recipe, RecipeEnd } from "./api.ts";

export type SettingRow = { label: string; value: string; translate?: boolean };

const TIER: Record<string, string> = { manual: "Manual", auto: "Automatic", full: "Full" };
const NETWORK: Record<string, string> = { off: "Not limited", allowlist: "Allowlist", strict: "Strict" };

/** The main lines of a recipe, in the order a person asks about a result: when, which model, how it was reached, what it was allowed, what it ran on. */
export function summaryRows(r: Recipe): SettingRow[] {
  const rows: SettingRow[] = [{ label: "Recorded", value: r.created_text }];
  rows.push({ label: "Model", value: [r.model.name, r.model.effort].filter(Boolean).join(" · ") });
  rows.push({ label: "Reached through", value: [r.model.kind, r.model.host, r.model.protocol].filter(Boolean).join(" · ") });
  rows.push({ label: "Action tier", value: TIER[r.permissions.action_tier] ?? r.permissions.action_tier, translate: true });
  const net = r.permissions.network;
  rows.push({ label: "Network rules", value: NETWORK[net.mode] ?? net.mode, translate: true });
  if (net.mode !== "off") rows.push({ label: "Hosts you added", value: net.hosts.length ? net.hosts.join(", ") : "none", translate: net.hosts.length === 0 });
  rows.push({ label: "Answer checks", value: r.permissions.answer_checks.verify ? "On" : "Off", translate: true });
  if (r.task.tools_off.length) rows.push({ label: "Tools switched off", value: r.task.tools_off.join(", ") });
  const program = [`Micro-Planet Bioscience ${r.environment.app_version}`, `Python ${r.environment.python}`, r.environment.r].filter(Boolean).join(" · ");
  rows.push({ label: "Program", value: program });
  rows.push({ label: "Instructions", value: `${r.instructions.sha256.slice(0, 12)} · ${r.instructions.chars} characters` });
  return rows;
}

/** Package versions, sorted by name, as "name version". */
export function packageLines(r: Recipe): string[] {
  return Object.entries(r.environment.packages)
    .sort(([a], [b]) => a.localeCompare(b))
    .map(([name, version]) => `${name} ${version}`);
}

/** The lines known only at the end of the task. */
export function endRows(end: RecipeEnd | null): SettingRow[] {
  if (!end) return [];
  return [
    { label: "Steps", value: String(end.steps) },
    { label: "Tool calls", value: String(end.receipts) },
    { label: "Files made", value: String(end.files.length) },
    { label: "Problems the checks left", value: String(end.verification_problems.length) },
  ];
}
