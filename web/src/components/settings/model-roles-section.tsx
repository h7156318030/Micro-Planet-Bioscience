"use client";

import { useEffect, useState } from "react";
import { getModels, setModelRoles, type ModelRoles, type ModelsView } from "@/lib/api";
import { useI18n } from "@/lib/i18n";
import { Card, Toggle } from "@/components/settings/ui";

type Note = { ok: boolean; text: string };
type RoleId = "planner" | "subagent" | "reviewer" | "checker" | "image" | "details" | "prompt" | "proactive" | "step";

const EFFORT_LABEL: Record<string, string> = { minimal: "Minimal", low: "Low", medium: "Medium", high: "High", xhigh: "Extra high", max: "Maximum" };
type IdKey = "planner_model_id" | "subagent_model_id" | "reviewer_model_id" | "checker_model_id" | "image_model_id" | "details_model_id" | "prompt_model_id" | "proactive_model_id" | "step_model_id";
type EffortKey = "planner_effort" | "subagent_effort" | "reviewer_effort" | "checker_effort" | "details_effort" | "prompt_effort" | "proactive_effort" | "step_effort";
const MODEL_KEY: Record<RoleId, IdKey> = {
  planner: "planner_model_id",
  subagent: "subagent_model_id",
  reviewer: "reviewer_model_id",
  checker: "checker_model_id",
  image: "image_model_id",
  details: "details_model_id",
  prompt: "prompt_model_id",
  proactive: "proactive_model_id",
  step: "step_model_id",
};
// the level each role uses; the picture role has none (the image model answers as it is)
const EFFORT_KEY: Partial<Record<RoleId, EffortKey>> = {
  planner: "planner_effort",
  subagent: "subagent_effort",
  reviewer: "reviewer_effort",
  checker: "checker_effort",
  details: "details_effort",
  prompt: "prompt_effort",
  proactive: "proactive_effort",
  step: "step_effort",
};
const ROWS: { id: RoleId; label: string; hint: string }[] = [
  {
    id: "planner",
    label: "Planning model",
    hint: "Drafts the plan for each task that is not simple, in both modes. Plan first waits for your approval; Fully automatic runs the plan at once, without approval.",
  },
  {
    id: "subagent",
    label: "Sub-agent model",
    hint: "Runs the sub-tasks the main agent hands off with delegate_task. Each sub-task shows as its own card in the session. A lower thinking strength makes sub-tasks faster.",
  },
  {
    id: "step",
    label: "Mechanical step model",
    hint: "Takes the turn that follows browser or Office steps which all succeeded (clicking, filling, writing). Reading, searching, planning and anything that failed stay on the main model. Off when no model is chosen. In a test on this computer it saved under a second per step.",
  },
  { id: "reviewer", label: "Reviewer model", hint: "Checks a finished answer when you press “Review” under it." },
  {
    id: "checker",
    label: "Result check model",
    hint: "Checks every finished answer against the task when “Result check” (below) is on. Its own model, separate from the Reviewer.",
  },
  {
    id: "image",
    label: "Picture model",
    hint: "Reads pictures the agent needs to check (the look_at_image tool). The main model cannot see pictures, so this model must accept image input.",
  },
  {
    id: "details",
    label: "Session details model",
    hint: "Writes the summary of a session (会话详情): its title, main findings and files. Low thinking strength is enough.",
  },
  {
    id: "prompt",
    label: "Prompt optimisation model",
    hint: "Rewrites a question before it is sent, when you press 优化提问 in the input box (提示词优化). Nothing is sent to the agent by this step.",
  },
];

/** The models the helper roles use, in one compact list: each role's model and thinking strength, the sub-agents that run at once, and
 *  the result check. The main model is set in Models and is not changed here. */
export function ModelRolesSection() {
  const { t } = useI18n();
  const [mv, setMv] = useState<ModelsView | null>(null);
  const [msg, setMsg] = useState<Note | null>(null);

  useEffect(() => {
    let alive = true;
    getModels()
      .then((m) => alive && setMv(m))
      .catch((e) => alive && setMsg({ ok: false, text: e instanceof Error ? e.message : String(e) }));
    return () => {
      alive = false;
    };
  }, []);

  if (!mv) return <p className={`text-sm ${msg ? "text-warn" : "text-soft"}`}>{msg ? msg.text : t("Loading…")}</p>;

  const save = async (patch: Partial<ModelRoles>, ok: string) => {
    try {
      setMv(await setModelRoles(patch));
      setMsg({ ok: true, text: ok });
    } catch (err) {
      setMsg({ ok: false, text: err instanceof Error ? err.message : String(err) });
    }
  };

  const mainLabel = mv.models.find((m) => m.id === mv.active.id)?.label ?? mv.active.model;
  // the levels a model accepts; "same as the main model" uses the main model's levels
  const levelsFor = (id: string | null): string[] => {
    if (!id) return mv.active.effort_options ?? [];
    return mv.models.find((m) => m.id === id)?.effort_options ?? [];
  };
  const selectCls = "w-full rounded-md border border-line bg-paper px-2.5 py-1.5 text-sm outline-none focus:border-accent disabled:opacity-50";

  return (
    <div className="space-y-4">
      {msg && (
        <p role="status" className={`rounded-lg border p-2.5 text-sm ${msg.ok ? "border-accent/50 text-accent" : "border-warn/50 text-warn"}`}>
          {msg.text}
        </p>
      )}

      <Card
        title={t("Helper models")}
        hint={t("Each helper role has its own model and thinking strength. The main model is set in Models and is not changed here.")}
      >
        <p className="text-sm text-soft">{t("Main model (set in Models, not changed here): {label}", { label: mainLabel })}</p>

        <ul className="divide-y divide-line">
          {ROWS.map((r) => {
            const modelValue = mv.roles[MODEL_KEY[r.id]] ?? "";
            const effortKey = EFFORT_KEY[r.id];
            const levels = effortKey ? levelsFor(mv.roles[MODEL_KEY[r.id]] ?? null) : [];
            return (
              <li key={r.id} className="grid gap-3 py-4 sm:grid-cols-[minmax(0,1fr)_11rem_11rem] sm:items-start">
                <div className="min-w-0">
                  <div className="text-sm font-medium">{t(r.label)}</div>
                  <p className="mt-0.5 text-xs leading-relaxed text-soft">{t(r.hint)}</p>
                  {r.id === "subagent" && (
                    <label className="mt-2 flex flex-wrap items-center gap-2 text-xs text-soft">
                      {t("Sub-agents that run at once")}
                      <select
                        value={mv.roles.subagent_max}
                        aria-label={t("Sub-agents that run at once")}
                        onChange={(e) => save({ subagent_max: Number(e.target.value) }, t("Saved. Applies from the next task."))}
                        className="rounded-md border border-line bg-paper px-2 py-1 text-sm outline-none focus:border-accent"
                      >
                        {[1, 2, 3, 4, 5, 6].map((n) => (
                          <option key={n} value={n}>
                            {n}
                          </option>
                        ))}
                      </select>
                    </label>
                  )}
                </div>
                <label className="text-xs text-soft">
                  {t("Model")}
                  <select
                    value={modelValue}
                    aria-label={t(r.label)}
                    onChange={(e) => save({ [MODEL_KEY[r.id]]: e.target.value || null } as Partial<ModelRoles>, t("Saved. Applies from the next task."))}
                    className={`mt-1 ${selectCls}`}
                  >
                    <option value="">{r.id === "step" ? t("Off (the main model)") : t("Same as the main model")}</option>
                    {mv.models
                      .filter((m) => !m.hidden)
                      .map((m) => (
                        <option key={m.id} value={m.id}>
                          {m.label}
                        </option>
                      ))}
                  </select>
                </label>
                {effortKey ? (
                  <label className="text-xs text-soft">
                    {t("Thinking strength")}
                    <select
                      value={mv.roles[effortKey] ?? ""}
                      disabled={levels.length === 0}
                      aria-label={t("{role} thinking strength", { role: t(r.label) })}
                      onChange={(e) => save({ [effortKey]: e.target.value || null } as Partial<ModelRoles>, t("Saved. Applies from the next task."))}
                      className={`mt-1 ${selectCls}`}
                    >
                      <option value="">{t("Model default")}</option>
                      {levels.map((l) => (
                        <option key={l} value={l}>
                          {t(EFFORT_LABEL[l] ?? l)}
                        </option>
                      ))}
                    </select>
                    {levels.length === 0 && <span className="mt-1 block text-xs text-soft">{t("This model's thinking strength cannot be adjusted.")}</span>}
                  </label>
                ) : (
                  <div className="hidden sm:block" />
                )}
              </li>
            );
          })}
        </ul>
      </Card>

      <Card title={t("Result check")} hint={t("The reviewer model checks the finished answer against what the task asked for, before you see it.")}>
        <Toggle
          checked={mv.roles.result_check}
          onChange={(v) => save({ result_check: v }, t("Saved. Applies from the next task."))}
          label={t("Check each answer before it is shown")}
          hint={t("Once on, it applies to every task in all three modes. If a requirement is missing, the agent does that part and answers again (at most twice). It costs extra model calls, so it is off by default. Each check shows as a “Result check” card under the answer.")}
        />
      </Card>
    </div>
  );
}
