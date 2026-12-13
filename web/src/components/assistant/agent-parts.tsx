"use client";

import { useState, type ReactNode } from "react";
import { Icon, type IconName } from "@/components/ui/icon";
import { BrandMark } from "@/components/ui/brand-mark";
import { ChatMarkdown } from "@/components/ui/markdown";
import { orbCssVars, useOrb } from "@/lib/orb";
import { answerPermission, apiBase, type AssistantAction, type AssistantMessage } from "@/lib/api";

/** The small pieces of the proactive agent's window: its mark, its buttons, its cards. They carry the look; proactive-agent.tsx carries the logic. */

export type T = (s: string, v?: Record<string, string | number>) => string;
type Task = NonNullable<AssistantMessage["meta"]["task"]>;

const RUNNING = ["running", "queued"];

/** The agent's mark: the same ball as the one on the page, small. */
export function AgentMark({ size = 32 }: { size?: number }) {
  const orb = useOrb();
  return (
    <span
      className="agent-orb relative grid shrink-0 place-items-center rounded-full text-on-accent"
      style={{ width: size, height: size, ...orbCssVars(orb), color: "var(--orb-glyph)" }}
      aria-hidden="true"
    >
      <BrandMark glyph={orb.glyph} size={Math.round(size * 0.82)} />
    </span>
  );
}

/** Three dots: an answer is on its way. */
export function TypingDots({ label }: { label: string }) {
  return (
    <span className="inline-flex items-center gap-1 py-1.5" role="status" aria-label={label}>
      {[0, 1, 2].map((i) => (
        <span key={i} className="agent-dot size-1.5 rounded-full bg-soft" style={{ animationDelay: `${i * 0.16}s` }} />
      ))}
    </span>
  );
}

/** A quiet icon button with its name as the tooltip and the screen-reader label. `on` marks a switch that is on. */
export function IconButton({
  icon,
  label,
  onClick,
  on = false,
  disabled = false,
  hot = false,
  expanded,
  size = 16,
}: {
  icon: IconName;
  label: string;
  onClick?: () => void;
  on?: boolean;
  disabled?: boolean;
  hot?: boolean;
  expanded?: boolean;
  size?: number;
}) {
  return (
    <button
      type="button"
      onClick={onClick}
      disabled={disabled}
      title={label}
      aria-label={label}
      aria-pressed={expanded === undefined ? on : undefined}
      aria-expanded={expanded}
      aria-haspopup={expanded === undefined ? undefined : "menu"}
      className={`grid size-8 shrink-0 place-items-center rounded-lg transition-colors disabled:opacity-40 ${
        hot ? "bg-warn/15 text-warn" : on ? "bg-accent-soft text-accent" : "text-soft hover:bg-card hover:text-ink"
      }`}
    >
      <Icon name={icon} size={size} />
    </button>
  );
}

/** A suggestion the researcher can send with one click. */
export function SuggestionChip({ icon, label, onClick, disabled }: { icon: IconName; label: string; onClick: () => void; disabled?: boolean }) {
  return (
    <button
      type="button"
      onClick={onClick}
      disabled={disabled}
      className="group flex items-center gap-2.5 rounded-xl border border-line bg-card px-3 py-2.5 text-left text-[13px] leading-snug text-ink hover:border-accent hover:bg-accent-soft/50 disabled:opacity-50"
    >
      <span className="grid size-7 shrink-0 place-items-center rounded-lg bg-accent-soft text-accent">
        <Icon name={icon} size={15} />
      </span>
      <span className="min-w-0">{label}</span>
    </button>
  );
}

/** The same suggestion as a small pill, for the row above the box once a chat has begun. */
export function SuggestionPill({ icon, label, onClick, disabled }: { icon: IconName; label: string; onClick: () => void; disabled?: boolean }) {
  return (
    <button
      type="button"
      onClick={onClick}
      disabled={disabled}
      className="inline-flex shrink-0 items-center gap-1.5 rounded-full border border-line bg-card px-2.5 py-1 text-xs text-soft hover:border-accent hover:text-accent disabled:opacity-50"
    >
      <Icon name={icon} size={12} />
      {label}
    </button>
  );
}

/** The task the agent started for a message: working (a pulse, the step, the time), finished (the answer, the files) or ended. */
export function TaskCard({ task, title, link, t, paragraphs }: { task: Task; title?: string; link?: string | null; t: T; paragraphs: (s: string) => string }) {
  const running = RUNNING.includes(task.state);
  const done = task.state === "done";
  const [decided, setDecided] = useState(false);
  const waiting = running && !decided ? task.progress?.waiting ?? null : null; // stopped at a request for the researcher's approval
  const answer = (choice: string) => {
    if (!waiting) return;
    setDecided(true);
    answerPermission(task.id, waiting.id, choice).catch(() => setDecided(false));
  };
  return (
    <div className="overflow-hidden rounded-xl border border-line bg-card/80">
      {running && <div className="agent-shimmer h-0.5 w-full" aria-hidden="true" />}
      <div className="space-y-2 px-3 py-2.5">
        {title && <p className="truncate text-[13px] font-semibold leading-tight text-ink">{title}</p>}
        <div className="flex items-center justify-between gap-2 text-xs">
          <span className={`flex min-w-0 items-center gap-2 ${running ? "text-accent" : done ? "text-accent" : "text-warn"}`}>
            {running ? (
              <span className="relative flex size-2 shrink-0" aria-hidden="true">
                <span className="absolute inset-0 animate-ping rounded-full bg-accent/50" />
                <span className="relative size-2 rounded-full bg-accent" />
              </span>
            ) : done ? (
              <span className="grid size-4 shrink-0 place-items-center rounded-full bg-accent text-on-accent" aria-hidden="true">
                <Icon name="check" size={11} />
              </span>
            ) : (
              <Icon name="attention" size={14} />
            )}
            <span className="truncate font-medium">
              {running ? t("The task is running…") : done ? t("Done") : t("The task ended: {state}", { state: task.state })}
            </span>
          </span>
        </div>
        {waiting && (
          <div className="flex flex-wrap items-center gap-2 rounded-lg border border-warn/40 bg-warn/10 px-2.5 py-2 text-xs">
            <span className="min-w-0 flex-1 text-ink">{t("Waiting for your approval: {what}", { what: waiting.title })}</span>
            <button type="button" onClick={() => answer("once")} className="rounded-md bg-accent px-2.5 py-1 font-medium text-on-accent">
              {t("Allow")}
            </button>
            {waiting.choices.includes("project") && (
              <button type="button" onClick={() => answer("project")} className="rounded-md border border-line bg-card px-2.5 py-1 hover:border-accent">
                {t("Always allow here")}
              </button>
            )}
            <button type="button" onClick={() => answer("deny")} className="rounded-md border border-line bg-card px-2.5 py-1 hover:border-warn">
              {t("Deny")}
            </button>
          </div>
        )}
        {done &&
          (task.answer ? (
            // The chat gives the agent's own short report of the task, not its answer repeated: the task session holds the full answer, and the whole text is one click away here.
            <div className="space-y-2">
              <div className="[&_.md]:text-[13.5px] [&_.md]:leading-[1.7]">
                <ChatMarkdown>{paragraphs(task.summary || task.answer)}</ChatMarkdown>
              </div>
              {task.summary && task.summary !== task.answer && (
                <details className="rounded-lg border border-line bg-paper px-3 py-1.5 text-xs">
                  <summary className="cursor-pointer select-none text-soft hover:text-ink">{t("Show the task's full answer")}</summary>
                  <div className="mt-2 [&_.md]:text-[13px] [&_.md]:leading-[1.65]">
                    <ChatMarkdown>{paragraphs(task.answer)}</ChatMarkdown>
                  </div>
                </details>
              )}
            </div>
          ) : (
            <p className="text-xs text-soft">{t("The task finished without an answer.")}</p>
          ))}
        {done && task.files && task.files.length > 0 && (
          <div className="flex flex-wrap gap-1.5">
            {task.files.map((f) => (
              <a
                key={f.path}
                href={`${apiBase()}/api/files?p=${encodeURIComponent(f.path)}&download=true`}
                className="inline-flex max-w-full items-center gap-1.5 rounded-lg border border-line bg-paper px-2 py-1 text-xs text-accent hover:border-accent"
              >
                <Icon name="files" size={12} />
                <span className="truncate">{f.name}</span>
              </a>
            ))}
          </div>
        )}
        {link && (
          <a href={link} className="inline-flex items-center gap-1 text-xs font-medium text-accent hover:underline">
            {t("Open the task")}
            <Icon name="arrow" size={12} />
          </a>
        )}
      </div>
    </div>
  );
}

/** What the agent proposes and the researcher decides: a draft, a task, a search, a change in an app. Nothing happens before the click. */
export function ProposalCard({
  action,
  t,
  onConfirm,
  onCancel,
}: {
  action: AssistantAction;
  t: T;
  onConfirm: () => void;
  onCancel: () => void;
}) {
  const [copied, setCopied] = useState(false);
  const isDraft = action.name === "draft";
  const quote = action.args?.prompt || action.args?.query;
  const copy = () => {
    const body = [action.args?.title, action.args?.body].filter(Boolean).join("\n\n");
    navigator.clipboard
      ?.writeText(body)
      .then(() => {
        setCopied(true);
        setTimeout(() => setCopied(false), 1600);
      })
      .catch(() => undefined);
  };
  return (
    <div className="space-y-2.5 rounded-xl border border-accent/35 bg-accent-soft/40 p-3">
      <div className="flex items-center gap-2 text-xs text-accent">
        <span className="grid size-5 place-items-center rounded-md bg-accent text-on-accent" aria-hidden="true">
          <Icon name={isDraft ? "pen" : "sparkle"} size={12} />
        </span>
        <span className="font-medium">{t("Waiting for your confirmation: {action}", { action: t(action.label) })}</span>
      </div>
      {quote && <p className="text-[13px] leading-snug text-ink">“{quote}”</p>}
      <div className="flex items-center justify-between gap-2">
        <span className="flex gap-1.5">
          <button type="button" onClick={onConfirm} className="rounded-lg bg-accent px-3 py-1.5 text-xs font-medium text-on-accent">
            {t("Confirm")}
          </button>
          <button type="button" onClick={onCancel} className="rounded-lg border border-line bg-card px-3 py-1.5 text-xs text-soft hover:text-ink">
            {t("Cancel")}
          </button>
        </span>
        {isDraft && (
          <button type="button" onClick={copy} className="inline-flex items-center gap-1 text-xs text-soft hover:text-accent">
            <Icon name="copy" size={12} />
            {copied ? t("Copied") : t("Copy")}
          </button>
        )}
      </div>
    </div>
  );
}

/** A small label with a mark: what the agent did with an action (done, failed). */
export function ActionTag({ ok, children }: { ok: boolean; children: ReactNode }) {
  return (
    <span className={`inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-micro ${ok ? "bg-accent-soft text-accent" : "bg-warn/10 text-warn"}`}>
      <Icon name={ok ? "check" : "close"} size={10} />
      {children}
    </span>
  );
}
