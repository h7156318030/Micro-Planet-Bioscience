"use client";

import { useEffect, useRef, useState } from "react";
import { Icon, type IconName } from "@/components/ui/icon";
import { getProjectSettings, putProjectSettings } from "@/lib/api";
import { useI18n } from "@/lib/i18n";
import { DELEGATIONS, TASK_MODES, type Delegation, type TaskMode } from "@/lib/workspace";
import { GOAL_ROUNDS, LOOP_MINUTES, LOOP_RUNS, intervalLabel, type RunStyle } from "@/lib/run-style";

export type ComposerOptionsProps = {
  mode: TaskMode;
  setTaskMode: (m: TaskMode) => void;
  delegation: Delegation;
  pickDelegation: (d: Delegation) => void;
  delegateCount: number | null;
  pickDelegateCount: (n: number | null) => void;
  running: boolean;
  isFavourite: boolean;
  canFavourite: boolean;
  onToggleFavourite: () => void;
  /** The project of the conversation: its memory switch is shown here. */
  projectId?: string;
  /** How the next message keeps going after its first run: once, until a goal is met, or repeated on a clock. */
  runStyle: RunStyle;
  setRunStyle: (s: RunStyle) => void;
};

const ROW = "flex w-full items-center gap-3 rounded-lg px-2.5 py-2 text-left text-sm hover:bg-accent-soft disabled:opacity-40";

/** A row with a switch, like the settings of a phone: the icon and the name on the left, the switch on the right. The longer explanation is the tooltip. */
function SwitchRow({ icon, label, hint, on, disabled, onToggle }: { icon: IconName; label: string; hint?: string; on: boolean; disabled?: boolean; onToggle: () => void }) {
  return (
    <button type="button" role="switch" aria-checked={on} title={hint} disabled={disabled} onClick={onToggle} className={ROW}>
      <Icon name={icon} size={16} className="shrink-0 text-soft" />
      <span className="min-w-0 flex-1 truncate">{label}</span>
      <span className={`relative h-5 w-9 shrink-0 rounded-full transition-colors ${on ? "bg-accent" : "bg-line"}`} aria-hidden="true">
        <span className={`absolute top-0.5 size-4 rounded-full bg-white shadow transition-all ${on ? "left-[18px]" : "left-0.5"}`} />
      </span>
    </button>
  );
}

/**
 * The composer's folded settings behind one button, as a flat list of one-line rows: fully automatic, sub-agents (with their count under it),
 * the project's memory, and the favourite for this question. A switch says what is on at a glance; the explanations are tooltips, not text
 * under every option. The button shows a dot while a setting is not the default.
 */
export function ComposerOptionsMenu(props: ComposerOptionsProps) {
  const { t } = useI18n();
  const [open, setOpen] = useState(false);
  const [memory, setMemory] = useState<boolean | null>(null); // null: not read yet (or the project has no settings to read)
  const ref = useRef<HTMLDivElement>(null);
  const auto = props.mode === "auto";
  const subagents = props.delegation !== "off";
  const nonDefault = props.mode !== "plan" || props.delegation !== "auto" || props.runStyle.kind !== "once";
  const style = props.runStyle;
  const modeHint = (id: TaskMode) => t(TASK_MODES.find((o) => o.id === id)?.hint ?? "");

  useEffect(() => {
    if (!open) return;
    const close = (e: MouseEvent) => {
      if (!ref.current?.contains(e.target as Node)) setOpen(false);
    };
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && setOpen(false);
    document.addEventListener("mousedown", close);
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("mousedown", close);
      document.removeEventListener("keydown", onKey);
    };
  }, [open]);

  // The project's memory switch is read when the menu opens.
  const { projectId } = props;
  useEffect(() => {
    if (!open || !projectId) return;
    let alive = true;
    getProjectSettings(projectId)
      .then((s) => alive && setMemory(!!s.memory_on))
      .catch(() => alive && setMemory(null));
    return () => {
      alive = false;
    };
  }, [open, projectId]);

  const toggleMemory = async () => {
    if (memory === null || !projectId) return;
    const next = !memory;
    setMemory(next);
    try {
      const current = await getProjectSettings(projectId);
      await putProjectSettings(projectId, { ...current, memory_on: next });
    } catch {
      setMemory(!next);
    }
  };

  return (
    <div ref={ref} className="relative">
      <button
        type="button"
        aria-haspopup="menu"
        aria-expanded={open}
        aria-label={t("More options")}
        title={t("More options")}
        onClick={() => setOpen((o) => !o)}
        className="relative grid h-8 w-8 place-items-center rounded-full border border-line text-soft hover:border-accent hover:text-ink"
      >
        <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" aria-hidden="true">
          <path d="M4 7h10M18 7h2M4 17h2M10 17h10" />
          <circle cx="16" cy="7" r="2" />
          <circle cx="8" cy="17" r="2" />
        </svg>
        {nonDefault && <span className="absolute right-0.5 top-0.5 size-1.5 rounded-full bg-accent ring-1 ring-card" aria-hidden="true" />}
      </button>

      {open && (
        <div role="menu" aria-label={t("More options")} className="absolute bottom-full left-0 z-20 mb-2 w-72 rounded-xl border border-line bg-panel p-1.5 shadow-lg">
          <SwitchRow
            icon="sparkle"
            label={t("Fully automatic")}
            hint={modeHint("auto")}
            on={auto}
            disabled={props.running}
            onToggle={() => props.setTaskMode(auto ? "plan" : "auto")}
          />
          <div className="px-2.5 py-2 text-sm" title={t("Goal: keep working, round after round, until the goal is met. Loop: run the same request again every so often. Both apply to the next message only.")}>
            <div className="flex items-center gap-3">
              <Icon name="history" size={16} className="shrink-0 text-soft" />
              <span className="min-w-0 flex-1 truncate">{t("Run")}</span>
              <div role="radiogroup" aria-label={t("Run")} className="flex shrink-0 overflow-hidden rounded-md border border-line text-xs">
                {(["once", "goal", "loop"] as const).map((k) => (
                  <button
                    key={k}
                    type="button"
                    role="radio"
                    aria-checked={style.kind === k}
                    disabled={props.running}
                    onClick={() => props.setRunStyle({ ...style, kind: k })}
                    className={`px-2 py-1 disabled:opacity-50 ${style.kind === k ? "bg-accent text-white" : "bg-card text-soft hover:text-ink"}`}
                  >
                    {k === "once" ? t("Once") : k === "goal" ? t("Goal") : t("Loop")}
                  </button>
                ))}
              </div>
            </div>
            {style.kind === "goal" && (
              <div className="mt-1 space-y-1 pl-7 text-xs text-soft">
                <p>{t("Write the goal as the message: what must be true at the end. The agent works until it is, then stops.")}</p>
                <label className="flex items-center justify-between gap-2">
                  {t("At most")}
                  <select aria-label={t("Rounds")} value={style.rounds} onChange={(e) => props.setRunStyle({ ...style, rounds: Number(e.target.value) })} className="rounded-md border border-line bg-card px-2 py-1 text-xs text-ink">
                    {GOAL_ROUNDS.map((n) => (
                      <option key={n} value={n}>
                        {t("{n} rounds", { n })}
                      </option>
                    ))}
                  </select>
                </label>
              </div>
            )}
            {style.kind === "loop" && (
              <div className="mt-1 space-y-1 pl-7 text-xs text-soft">
                <p>{t("The message is run now and again on the clock, in this conversation.")}</p>
                <label className="flex items-center justify-between gap-2">
                  {t("Every")}
                  <select aria-label={t("Interval")} value={style.minutes} onChange={(e) => props.setRunStyle({ ...style, minutes: Number(e.target.value) })} className="rounded-md border border-line bg-card px-2 py-1 text-xs text-ink">
                    {LOOP_MINUTES.map((n) => (
                      <option key={n} value={n}>
                        {intervalLabel(n)}
                      </option>
                    ))}
                  </select>
                </label>
                <label className="flex items-center justify-between gap-2">
                  {t("At most")}
                  <select aria-label={t("Runs")} value={style.runs} onChange={(e) => props.setRunStyle({ ...style, runs: Number(e.target.value) })} className="rounded-md border border-line bg-card px-2 py-1 text-xs text-ink">
                    {LOOP_RUNS.map((n) => (
                      <option key={n} value={n}>
                        {t("{n} runs", { n })}
                      </option>
                    ))}
                  </select>
                </label>
              </div>
            )}
          </div>
          <div className="flex items-center gap-3 px-2.5 py-2 text-sm" title={t("Sub-agents are for long jobs only; the choice here limits when the agent may start one")}>
            <Icon name="compute" size={16} className="shrink-0 text-soft" />
            <span className="min-w-0 flex-1 truncate">{t("Sub-agents")}</span>
            <div role="radiogroup" aria-label={t("Sub-agents")} className="flex shrink-0 overflow-hidden rounded-md border border-line text-xs">
              {DELEGATIONS.map((o) => (
                <button
                  key={o.id}
                  type="button"
                  role="radio"
                  aria-checked={props.delegation === o.id}
                  title={t(o.hint)}
                  disabled={props.running}
                  onClick={() => props.pickDelegation(o.id as Delegation)}
                  className={`px-2 py-1 disabled:opacity-50 ${props.delegation === o.id ? "bg-accent text-white" : "bg-card text-soft hover:text-ink"}`}
                >
                  {t(o.label)}
                </button>
              ))}
            </div>
          </div>
          {subagents && (
            <label className="flex items-center justify-between gap-2 py-1 pl-10 pr-2.5 text-xs text-soft">
              {t("Number of sub-agents")}
              <select
                aria-label={t("Number of sub-agents")}
                title={t("The most sub-agents that run at once; the model decides at any stage whether to use them, and how many")}
                value={props.delegateCount ?? ""}
                disabled={props.running}
                onChange={(e) => props.pickDelegateCount(e.target.value ? Number(e.target.value) : null)}
                className="rounded-md border border-line bg-card px-2 py-1 text-xs text-ink disabled:opacity-50"
              >
                <option value="">{t("Count: from Settings")}</option>
                {[1, 2, 3, 4, 5, 6].map((n) => (
                  <option key={n} value={n}>
                    {t("{n} at once", { n: String(n) })}
                  </option>
                ))}
              </select>
            </label>
          )}
          {projectId && (
            <SwitchRow
              icon="history"
              label={t("Memory")}
              hint={t("Use what was remembered in this project's tasks")}
              on={!!memory}
              disabled={memory === null}
              onToggle={toggleMemory}
            />
          )}
          <button
            type="button"
            role="menuitemcheckbox"
            disabled={!props.canFavourite}
            aria-checked={props.isFavourite}
            title={props.isFavourite ? t("Remove this question from favourites") : t("Save this question as a favourite")}
            onClick={props.onToggleFavourite}
            className={ROW}
          >
            <Icon name="star" size={16} className={`shrink-0 ${props.isFavourite ? "text-accent" : "text-soft"}`} />
            <span className="min-w-0 flex-1 truncate">{props.isFavourite ? t("Favourite") : t("Save as favourite")}</span>
          </button>
        </div>
      )}
    </div>
  );
}
