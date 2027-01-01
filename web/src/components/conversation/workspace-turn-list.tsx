"use client";

import type { Dispatch, RefObject, SetStateAction } from "react";
import { ActionIcon, ActivityPhaseIcon, AssistantBadge, CopyButton, EventView, ProcessGroup } from "@/components/conversation/events";
import { AskChoices } from "@/components/conversation/askchoices";
import { FollowUps } from "@/components/conversation/followups";
import { MissingPackBanner } from "@/components/conversation/missing-pack-banner";
import { PermissionCard } from "@/components/conversation/permission-card";
import { PlanDraft, type Approval, type Draft } from "@/components/conversation/plan-draft";
import { SkillDraftDialog } from "@/components/conversation/skill-draft";
import { SkillSuggestionBar } from "@/components/conversation/skill-suggestion-bar";
import { LiveDraft, StepCards } from "@/components/conversation/steps";
import { callDetail, callSummary } from "@/components/library/compute-panel";
import { applyWorldModel, extractWorldModel, fileUrl, type Artifact, type TaskRecord } from "@/lib/api";
import { usePreview } from "@/components/results/file-preview";
import { buildLedger } from "@/lib/citations";
import { useI18n } from "@/lib/i18n";
import { observationTexts } from "@/lib/trace";
import { ratingOf, secondsOf, voteOf } from "@/lib/turn-view";
import { artifactsOf, attachmentsOf, clock, groupEvents, HIDDEN, isReminder, mediaOf, REVISE_PROMPT, STATE_LABEL, type TaskMode } from "@/lib/workspace";

interface WorkspaceTurnListProps {
  shownTurns: TaskRecord[];
  liveId: string | null;
  running: boolean;
  elapsed: number;
  editing: { id: string; text: string } | null;
  setEditing: Dispatch<SetStateAction<{ id: string; text: string } | null>>;
  resendEdited: (taskId: string, text: string) => Promise<void>;
  setPrompt: (value: string | ((prev: string) => string)) => void;
  input: RefObject<HTMLTextAreaElement | null>;
  review: (taskId: string) => Promise<void>;
  reviewing: string | null;
  startTask: (raw: string, approval?: Approval, taskMode?: TaskMode) => Promise<void>;
  forkFrom: (text: string) => void;
  projectId: string;
  vote: (taskId: string, v: "up" | "down" | null) => Promise<void>;
  rate: (taskId: string, score: number | null, comment: string) => Promise<void>;
  roleOfPath: Map<string, string | undefined>;
  skillFor: string | null;
  setSkillFor: Dispatch<SetStateAction<string | null>>;
  skillDraftMode: "classic" | "evolve";
  setSkillDraftMode: Dispatch<SetStateAction<"classic" | "evolve">>;
  skillNote: string | null;
  setSkillNote: Dispatch<SetStateAction<string | null>>;
  liveDraft: string;
  checking: boolean;
  lastStatus: string;
  sending: string | null;
  drafting: boolean;
  draft: Draft | null;
  setDraft: Dispatch<SetStateAction<Draft | null>>;
}

export function WorkspaceTurnList({
  shownTurns,
  liveId,
  running,
  elapsed,
  editing,
  setEditing,
  resendEdited,
  setPrompt,
  input,
  review,
  reviewing,
  startTask,
  forkFrom,
  projectId,
  vote,
  rate,
  roleOfPath,
  skillFor,
  setSkillFor,
  skillDraftMode,
  setSkillDraftMode,
  skillNote,
  setSkillNote,
  liveDraft,
  checking,
  lastStatus,
  sending,
  drafting,
  draft,
  setDraft,
}: WorkspaceTurnListProps) {
  const { t } = useI18n();
  const openPreview = usePreview();

  return (
    <>
      {shownTurns.map((turn, ti) => {
        const isLast = ti === shownTurns.length - 1;
        const hasReview = turn.events.some((e) => e.type === "review");
        const sugg = turn.events.find((e) => e.type === "suggestions");
        const ask = turn.events.find((e) => e.type === "ask");
        const priorAndCurrentEvents = shownTurns.slice(0, ti + 1).flatMap((tItem) => tItem.events);
        const turnLedger = buildLedger(priorAndCurrentEvents);
        const turnSources = shownTurns.slice(0, ti + 1).flatMap((tItem) => observationTexts(tItem.events, tItem.prompt));
        const live = turn.id === liveId;
        const turnSeconds = secondsOf(turn, live, elapsed);
        const showProcessCount = turn.events.some((e) => e.type === "code" || e.type === "tool" || e.type === "reasoning" || e.type === "observation" || e.type === "subagent");
        const hasStreamingAnswer = Boolean(liveDraft && !liveDraft.startsWith("<think>") && !(/<execute>/.test(liveDraft) && !liveDraft.includes("<solution>")));
        return (
          <div key={turn.id} id={`turn-${turn.id}`} className="space-y-5 pr-8" data-turn={turn.id}>
            <div className="group ml-auto w-fit max-w-[82%]">
              {editing?.id === turn.id ? (
                <div className="rounded-2xl rounded-br-md border border-line bg-user-bubble p-3 shadow-xs">
                  <textarea
                    value={editing.text}
                    onChange={(e) => setEditing({ id: turn.id, text: e.target.value })}
                    rows={3}
                    aria-label={t("Edit the question")}
                    className="w-full resize-y rounded-lg border border-line bg-card px-3 py-2 text-sm outline-none focus:border-accent"
                  />
                  {running && <p className="mt-2 text-xs text-warn">{t("Sending stops the running task first, then sends this question again.")}</p>}
                  <div className="mt-2 flex justify-end gap-2 text-xs">
                    <button type="button" onClick={() => setEditing(null)} className="rounded-md px-2.5 py-1 text-soft hover:text-ink">
                      {t("Cancel")}
                    </button>
                    <button
                      type="button"
                      disabled={!editing.text.trim()}
                      onClick={() => resendEdited(turn.id, editing.text)}
                      className="rounded-lg bg-accent px-3 py-1 text-xs font-medium text-on-accent disabled:opacity-40"
                    >
                      {t("Send edited question")}
                    </button>
                  </div>
                </div>
              ) : (
                <div className="space-y-1.5">
                  {(() => {
                    const attached = attachmentsOf(turn.events);
                    if (!attached.length) return null;
                    return (
                      <div className="flex flex-wrap justify-end gap-1.5" aria-label={t("Attached files")}>
                        {attached.map((f) => {
                          const dot = f.name.lastIndexOf(".");
                          const ext = dot > 0 && dot < f.name.length - 1 ? f.name.slice(dot + 1, dot + 5).toUpperCase() : "FILE";
                          const kind: Artifact["kind"] = /\.(png|jpe?g|gif|webp|bmp|svg)$/i.test(f.name)
                            ? "image"
                            : /\.pdf$/i.test(f.name)
                              ? "pdf"
                              : /\.(html?|htm)$/i.test(f.name)
                                ? "html"
                                : /\.(mp4|webm|mov|m4v)$/i.test(f.name)
                                  ? "video"
                                  : /\.(csv|tsv|xlsx|xlsm|xls)$/i.test(f.name)
                                    ? "table"
                                    : "text";
                          return (
                            <a
                              key={f.path}
                              href={fileUrl(f.path)}
                              target="_blank"
                              rel="noreferrer"
                              title={f.name}
                              onClick={(e) => {
                                if (openPreview && !e.ctrlKey && !e.metaKey) {
                                  e.preventDefault();
                                  openPreview({ name: f.name, path: f.path, kind });
                                }
                              }}
                              className="inline-flex max-w-[18rem] items-center gap-2 rounded-xl border border-line bg-card px-2.5 py-1.5 text-xs text-ink shadow-xs transition-colors hover:border-accent hover:text-accent"
                            >
                              <span className="grid h-6 min-w-[2rem] shrink-0 place-items-center rounded-md bg-accent-soft px-1 text-[9.5px] font-semibold text-accent">
                                {ext}
                              </span>
                              <span className="truncate font-medium">{f.name}</span>
                            </a>
                          );
                        })}
                      </div>
                    );
                  })()}
                  <div data-prompt className="rounded-2xl rounded-tr-sm border border-line/70 bg-panel/55 px-4 py-2 text-[14.5px] font-medium leading-[1.65] text-ink whitespace-pre-wrap select-text">
                    {turn.prompt}
                  </div>
                </div>
              )}
              {editing?.id !== turn.id && (
                <div className="mt-0.5 flex justify-end gap-1 opacity-0 transition-opacity focus-within:opacity-100 group-hover:opacity-100">
                  <CopyButton icon text={turn.prompt} label={t("Copy question")} />
                  <button
                    type="button"
                    title={t("Edit")}
                    aria-label={t("Edit")}
                    className="grid size-7 place-items-center rounded-md text-soft hover:bg-card hover:text-ink"
                    onClick={() => setEditing({ id: turn.id, text: turn.prompt })}
                  >
                    <ActionIcon name="pencil" />
                  </button>
                  <button
                    type="button"
                    title={t("Put back in input")}
                    aria-label={t("Put back in input")}
                    className="grid size-7 place-items-center rounded-md text-soft hover:bg-card hover:text-ink"
                    onClick={() => {
                      setPrompt(turn.prompt);
                      input.current?.focus();
                    }}
                  >
                    <ActionIcon name="back" />
                  </button>
                </div>
              )}
            </div>
            {groupEvents(turn.events.filter((e) => !HIDDEN.has(e.type) && !isReminder(e))).map((g) => {
              const items = g.items.map((ev) =>
                ev.type === "steer" ? (
                  <div key={ev.seq} className="group ml-auto max-w-[85%]" data-steer>
                    <div className="rounded-2xl rounded-br-sm border border-accent/50 bg-accent-soft/60 px-4 py-2.5 whitespace-pre-wrap select-text">
                      {ev.text}
                    </div>
                    <div className="mt-0.5 text-right text-xs text-soft">{t("Sent while the task was running")}</div>
                  </div>
                ) : (
                  <div key={ev.seq} id={`ev-${turn.id}-${ev.seq}`}>
                    <EventView
                      ev={ev}
                      onReview={ev.type === "answer" && !live ? () => review(turn.id) : undefined}
                      onRevise={ev.type === "review" && !live && isLast ? () => startTask(REVISE_PROMPT) : undefined}
                      reviewing={reviewing === turn.id}
                      hasReview={hasReview}
                      ledger={turnLedger}
                      sourceText={turnSources}
                      turnId={turn.id}
                      onFork={forkFrom}
                      onSaveWorldModel={
                        ev.type === "answer" && !live
                          ? async (answerText: string) => {
                              const pid = projectId || "quick";
                              const delta = await extractWorldModel(pid, {
                                task_id: turn.id,
                                text: answerText,
                                question: turn.prompt,
                              });
                              const saved = await applyWorldModel(pid, { ...delta, note: `from_task_${turn.id}` });
                              return t("Saved to Research Model (v{v})", { v: saved.version });
                            }
                          : undefined
                      }
                      vote={voteOf(turn)}
                      onVote={(v) => vote(turn.id, v)}
                      rating={ratingOf(turn)}
                      onRate={(score, comment) => rate(turn.id, score, comment)}
                      callInfo={ev.type === "answer" ? callSummary(turn.events) : undefined}
                      callDetail={ev.type === "answer" ? callDetail(turn.events) : undefined}
                      media={ev.type === "answer" ? mediaOf(turn.events).filter((a) => roleOfPath.get(a.path) === "final") : undefined}
                      deliverables={ev.type === "answer" ? artifactsOf(turn.events).filter((a) => roleOfPath.get(a.path) === "final") : undefined}
                      hideBadge={ev.type === "answer" ? showProcessCount : undefined}
                    />
                  </div>
                ),
              );
              return g.process ? (
                <ProcessGroup key={g.items[0].seq} items={g.items} live={live} elapsedSeconds={turnSeconds}>
                  <StepCards items={g.items} turnId={turn.id} live={live} />
                </ProcessGroup>
              ) : (
                items
              );
            })}
            {!live && isLast && (
              <MissingPackBanner
                events={turn.events}
                onRetry={() => startTask(turn.prompt)}
              />
            )}
            {!live && isLast && !skillFor && !skillNote?.startsWith(`${turn.id}:`) && turn.events.some((e) => e.type === "answer") && (
              <SkillSuggestionBar
                taskId={turn.id}
                onOpenDraft={() => {
                  setSkillDraftMode("evolve");
                  setSkillFor(turn.id);
                }}
              />
            )}
            {skillFor === turn.id && (
              <SkillDraftDialog
                taskId={turn.id}
                mode={skillDraftMode}
                onClose={() => {
                  setSkillFor(null);
                  setSkillDraftMode("classic");
                }}
                onSaved={(id) => {
                  setSkillFor(null);
                  setSkillDraftMode("classic");
                  setSkillNote(`${turn.id}:${id}`);
                }}
              />
            )}
            {skillNote?.startsWith(`${turn.id}:`) && (
              <p role="status" className="mt-2 text-xs text-accent">
                {t("Saved to your skills: {name}", { name: skillNote.slice(turn.id.length + 1) })}
              </p>
            )}
            {live && liveDraft && (!showProcessCount || hasStreamingAnswer) && (
              <LiveDraft text={liveDraft} elapsedSeconds={showProcessCount ? undefined : turnSeconds} />
            )}
            {live && (checking || (!showProcessCount && !liveDraft)) && !hasStreamingAnswer && (
              <div className="flex items-center gap-2">
                <AssistantBadge live />
                <p role="status" aria-live="polite" className="inline-flex min-w-0 max-w-full items-center gap-2 rounded-lg border border-line/60 bg-panel/55 px-2.5 py-1 text-[13px] text-soft">
                  <ActivityPhaseIcon phase="thinking" />
                  <span className="mp-shimmer font-medium">
                    {checking
                      ? liveDraft
                        ? t("Checking sources and revising the answer; the version above is the one before revision…")
                        : t("Checking the sources and specific facts in the answer; the answer will be given after the check…")
                      : t(STATE_LABEL[lastStatus] ?? "Working…")}
                  </span>
                  {turnSeconds > 0 && <span className="shrink-0 tabular-nums text-accent">· {clock(Math.max(0, Math.round(turnSeconds)))}</span>}
                </p>
              </div>
            )}
            {turn.status === "interrupted" && <p className="text-sm text-warn">{t("This task was interrupted when the service restarted.")}</p>}
            {isLast && !live && sugg && sugg.type === "suggestions" && sugg.items.length > 0 && (
              <FollowUps items={sugg.items} onPick={(q) => startTask(q)} />
            )}
            {isLast && !live && ask && ask.type === "ask" && ask.options.length > 0 && (
              <AskChoices options={ask.options} onPick={(q) => startTask(q)} />
            )}
            {(() => {
              const perm = [...turn.events].reverse().find((e) => e.type === "permission");
              if (!perm || perm.type !== "permission") return null;
              const after = turn.events.slice(turn.events.indexOf(perm) + 1);
              if (after.some((e) => ["observation", "code", "answer", "tool", "error", "cancelled", "done"].includes(e.type))) return null;
              return <PermissionCard taskId={turn.id} request={perm} />;
            })()}
          </div>
        );
      })}
      {sending && !draft && (
        <div className="ml-auto max-w-[82%] rounded-2xl rounded-br-md border border-line/70 bg-user-bubble px-4 py-2.5 text-[15px] leading-[1.68] text-ink whitespace-pre-wrap shadow-xs">{sending}</div>
      )}
      {(drafting || sending) && !draft && (
        <p role="status" className="flex items-center gap-2 text-sm text-soft">
          <span className="pulse inline-block h-2 w-2 rounded-full bg-accent" />
          {drafting ? t("Drafting a plan…") : t("Sending…")}
        </p>
      )}
      {draft && (
        <>
          <div className="ml-auto max-w-[82%] rounded-2xl rounded-br-md border border-line/70 bg-user-bubble px-4 py-2.5 text-[15px] leading-[1.68] text-ink whitespace-pre-wrap shadow-xs">
            {draft.prompt}
          </div>
          <PlanDraft
            draft={draft}
            onApprove={(a) => startTask(draft.prompt, a, "plan")}
            onSkip={() => startTask(draft.prompt, undefined, "plan")}
            onCancel={() => {
              setPrompt(draft.prompt);
              setDraft(null);
            }}
          />
        </>
      )}
    </>
  );
}
