// The setup wizard's steps (U1-1): each one is a check from /api/doctor, in the order a new user needs them.
// Required steps must be done before Biomni can answer; optional steps only limit some tools.
import type { CheckRow } from "./setup-check.ts";

export type StepState = "done" | "todo" | "optional";
export type SetupStep = { id: string; label: string; state: StepState; detail: string; fix: string; href: string };

const STEPS: { id: string; label: string; required: boolean; href: string }[] = [
  { id: "model", label: "Connect a model", required: true, href: "/settings?section=models" },
  { id: "agent", label: "Start the agent", required: true, href: "/settings?section=runtime" },
  { id: "storage", label: "Let Micro-Planet Bioscience write its data", required: true, href: "/settings?section=general" },
  { id: "secrets", label: "Store your keys safely", required: false, href: "/settings?section=general" },
  { id: "python", label: "Install the analysis packages", required: false, href: "/settings?section=general" },
  { id: "r", label: "Install R (optional)", required: false, href: "/settings?section=general" },
];

export function buildSetupSteps(checks: (CheckRow & { id?: string })[]): SetupStep[] {
  return STEPS.map((s) => {
    const c = checks.find((x) => x.id === s.id);
    if (!c) return { id: s.id, label: s.label, state: s.required ? "todo" : "optional", detail: "Not checked yet.", fix: "", href: s.href };
    const state: StepState = c.status === "ok" ? "done" : s.required ? "todo" : "optional";
    return { id: s.id, label: s.label, state, detail: c.detail, fix: c.fix ?? "", href: s.href };
  });
}

/** Whether Biomni can answer now, and how many required and optional steps are still open. */
export function setupSummary(steps: SetupStep[]): { ready: boolean; required: number; optional: number } {
  const required = steps.filter((s) => s.state === "todo").length;
  const optional = steps.filter((s) => s.state === "optional").length;
  return { ready: required === 0, required, optional };
}
