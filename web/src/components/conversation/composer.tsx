"use client";

import { useEffect, useMemo, useState, type Dispatch, type ReactNode, type RefObject, type SetStateAction } from "react";
import { usePrompt } from "@/lib/prompt-store";
import { AttachMenu } from "@/components/conversation/attach-menu";
import { AttachmentCards, type PastedText, type UploadingFile } from "@/components/conversation/attachment-cards";
import { MentionMenu, activeTrigger } from "@/components/conversation/mention-box";
import { ModelPicker } from "@/components/conversation/model-picker";
import type { PanelId } from "@/components/shell/layout-menu";
import { PlanStrip } from "@/components/conversation/plan-strip";
import { SlashMenu, filterCommands, slashQuery, type SlashCommand } from "@/components/conversation/slash";
import { Tips } from "@/components/shell/tips";
import { ComposerOptionsMenu } from "@/components/conversation/composer-options-menu";
import type { RunStyle } from "@/lib/run-style";
import { ContextGauge } from "@/components/conversation/context-gauge";
import { optimizePrompt, type Health, type Mention, type PlanStep, type TaskRecord } from "@/lib/api";
import { useI18n } from "@/lib/i18n";
import { Icon } from "@/components/ui/icon";
import type { Delegation, TaskMode } from "@/lib/workspace";

type Setter<T> = Dispatch<SetStateAction<T>>;
export type MenuState = { start: number; query: string; trigger: "@" | "#" | "/" };

export type ComposerProps = {
  setPrompt: Setter<string>;
  input: RefObject<HTMLTextAreaElement | null>;
  picked: Mention[];
  setPicked: Setter<Mention[]>;
  menu: MenuState | null;
  setMenu: Setter<MenuState | null>;
  slashIndex: number;
  setSlashIndex: Setter<number>;
  runCommand: (c: SlashCommand) => void;
  recall: number | null;
  setRecall: Setter<number | null>;
  history: string[];
  dropping: boolean;
  setDropping: Setter<boolean>;
  attachFiles: (files: FileList | File[]) => void | Promise<void>;
  uploadScope: string;
  /** The conversation's project (its memory switch is in the options menu). */
  projectId?: string;
  submit: (raw: string) => void | Promise<void>;
  steerNow: (raw: string) => void | Promise<void>;
  running: boolean;
  liveId: string | null;
  cancelTask: (id: string) => void;
  /** Saves the conversation's last finished task as a skill (the ＋ menu). */
  onSaveSkill?: () => void;
  /** True once a task has finished in this conversation. */
  canSaveSkill?: boolean;
  /** True while the conversation is being replayed: the box is hidden, the replay bar takes its place. */
  replaying?: boolean;
  ready: boolean;
  offline: boolean;
  drafting: boolean;
  draft: unknown;
  turns: TaskRecord[];
  health: Health | null;
  formError: string | null;
  plan: PlanStep[] | null;
  panels: Record<PanelId, boolean>;
  /** Files still uploading, or whose upload failed. */
  uploads: UploadingFile[];
  dismissUpload: (id: string) => void;
  favourite: { items: string[]; toggle: (text: string) => void };
  mode: TaskMode;
  setTaskMode: (m: TaskMode) => void;
  delegation: Delegation;
  pickDelegation: (d: Delegation) => void;
  delegateCount: number | null;
  pickDelegateCount: (n: number | null) => void;
  runStyle: RunStyle;
  setRunStyle: (s: RunStyle) => void;
};

/** The composer under the conversation (N4): the hint, the to-do strip, the attachments and the text box with its menus, and one row of
 *  controls: attach, the folded options (how the task runs, sub-agents, and what is done with the question), then on the right the
 *  context gauge, the model and send or stop. The page keeps the state and the handlers; this component lays them out. */
export function Composer(props: ComposerProps) {
  const {
    setPrompt, input, picked, setPicked, menu, setMenu, slashIndex, setSlashIndex, runCommand, recall, setRecall,
    history, dropping, setDropping, attachFiles, uploadScope, projectId, submit, steerNow, running, liveId, cancelTask, onSaveSkill, canSaveSkill = false, replaying = false, ready, offline, drafting,
    draft, turns, health, formError, plan, panels, uploads, dismissUpload, favourite, mode, setTaskMode, delegation, pickDelegation, delegateCount, pickDelegateCount, runStyle, setRunStyle,
  } = props;
  const { t } = useI18n();
  const prompt = usePrompt();  // the text lives in the store (lib/prompt-store.ts): only this component re-renders on a keystroke
  // Long pastes are kept here as attachments; they are sent with the question and removed from the box.
  const [pastes, setPastes] = useState<PastedText[]>([]);
  const hasFiles = picked.some((m) => m.kind === "file");
  const hasText = prompt.trim().length > 0 || pastes.length > 0 || hasFiles;
  const outgoing = () => {
    const body = [prompt.trim(), ...pastes.map((x) => `[${x.label}]\n${x.text}`)].filter(Boolean).join("\n\n");
    return body || (hasFiles ? t("Please analyze the attached file(s).") : "");
  };
  const sendText = (text: string) => {
    if (!text.trim()) return;
    setPastes([]);
    void submit(text);
  };
  const slashQ = slashQuery(prompt);
  const slashItems = useMemo(() => (slashQ === null ? [] : filterCommands(slashQ)), [slashQ]);
  useEffect(() => {
    const el = input.current;
    if (!el) return;
    el.style.height = "auto";
    el.style.height = `${Math.min(el.scrollHeight, 220)}px`;
  }, [prompt, input]);
  // 优化提问 (AIPOCH): the question is rewritten by the prompt-optimisation model; the user reads it and sends it, or edits it first.
  const [optimizing, setOptimizing] = useState(false);
  const [optimizeError, setOptimizeError] = useState<string | null>(null);
  const optimize = async () => {
    const text = prompt.trim();
    if (!text || optimizing) return;
    setOptimizing(true);
    setOptimizeError(null);
    try {
      const r = await optimizePrompt(text);
      setPrompt(r.text);
      input.current?.focus();
    } catch (e) {
      setOptimizeError(e instanceof Error ? e.message : String(e));
    } finally {
      setOptimizing(false);
    }
  };

  return (
        <div className={`border-t border-line bg-panel px-5 py-4${replaying ? " hidden" : ""}`}>
          <div className="mx-auto max-w-3xl">
            <Tips />
            {panels.plan && plan && running && <PlanStrip steps={plan} live={running} />}
            {formError &&<p className="mb-2 text-sm text-warn">{formError}</p>}
            {(picked.length > 0 || uploads.length > 0 || pastes.length > 0) && (
              <AttachmentCards
                files={picked.filter((m) => m.kind === "file")}
                uploads={uploads}
                texts={pastes}
                onRemoveText={(id) => setPastes((list) => list.filter((x) => x.id !== id))}
                onRemove={(m) => {
                  setPicked((p) => p.filter((x) => x !== m));
                  setPrompt((p) => p.replace(`@${m.label} `, "").replace(`@${m.label}`, ""));
                }}
                onDismissUpload={dismissUpload}
              />
            )}
            {picked.some((m) => m.kind !== "file") && (
              <div className="mb-2 flex flex-wrap gap-1.5">
                {picked
                  .filter((m) => m.kind !== "file")
                  .map((m) => (
                    <span key={`${m.kind}:${m.id}`} className="inline-flex items-center gap-1 rounded-full bg-accent-soft px-2.5 py-0.5 text-xs">
                      @{m.label}
                      <button type="button" title={t("Remove")} onClick={() => setPicked((p) => p.filter((x) => x !== m))} className="text-soft hover:text-warn">
                        ✕
                      </button>
                    </span>
                  ))}
              </div>
            )}
            <div
              className={`relative rounded-2xl border bg-card p-3 shadow-sm focus-within:border-accent ${dropping ? "border-accent bg-accent-soft" : "border-line"}`}
              onDragOver={(e) => {
                if (e.dataTransfer.types.includes("Files")) {
                  e.preventDefault();
                  e.stopPropagation();
                  setDropping(true);
                }
              }}
              onDragLeave={() => setDropping(false)}
              onDrop={(e) => {
                e.preventDefault();
                e.stopPropagation();
                setDropping(false);
                attachFiles(e.dataTransfer.files);
              }}
            >
              {dropping && <p className="pointer-events-none absolute inset-0 z-10 grid place-items-center text-sm text-accent">{t("Release to upload to the drive and cite it")}</p>}
              {slashItems.length > 0 && !menu && <SlashMenu items={slashItems} index={Math.min(slashIndex, slashItems.length - 1)} onPick={runCommand} />}
              {menu && (
                <MentionMenu
                  query={menu.query}
                  trigger={menu.trigger}
                  onClose={() => setMenu(null)}
                  onPick={(m) => {
                    const caret = input.current?.selectionStart ?? prompt.length;
                    const sign = m.kind === "session" ? "#" : menu.trigger === "/" ? "/" : "@";  // what the user typed stays readable in the message
                    const next = `${prompt.slice(0, menu.start)}${sign}${m.label} ${prompt.slice(caret)}`;
                    setPrompt(next);
                    setPicked((p) => (p.some((x) => x.kind === m.kind && x.id === m.id) ? p : [...p, m]));
                    setMenu(null);
                    input.current?.focus();
                  }}
                />
              )}
              <textarea
                ref={input}
                value={prompt}
                onChange={(e) => {
                  setPrompt(e.target.value);
                  setRecall(null);
                  setSlashIndex(0);
                  setMenu(activeTrigger(e.target.value, e.target.selectionStart));
                }}
                onPaste={(e) => {
                  if (e.clipboardData.files.length) {
                    e.preventDefault();
                    attachFiles(e.clipboardData.files);
                    return;
                  }
                  const text = e.clipboardData.getData("text/plain");
                  if (text.length > 600 || text.split("\n").length > 12) {
                    e.preventDefault();
                    setPastes((list) => [...list, { id: `${Date.now()}`, label: `${t("Pasted text")} ${list.length + 1}`, text }]);
                  }
                }}
                onClick={(e) => setMenu(activeTrigger(prompt, e.currentTarget.selectionStart))}
                onKeyDown={(e) => {
                  if (e.nativeEvent.isComposing) return;
                  if (slashItems.length > 0 && !menu) {
                    const at = Math.min(slashIndex, slashItems.length - 1);
                    if (e.key === "ArrowDown" || e.key === "ArrowUp") {
                      e.preventDefault();
                      setSlashIndex((at + (e.key === "ArrowDown" ? 1 : slashItems.length - 1)) % slashItems.length);
                      return;
                    }
                    if (e.key === "Enter" || e.key === "Tab") {
                      e.preventDefault();
                      runCommand(slashItems[at]);
                      return;
                    }
                    if (e.key === "Escape") {
                      setPrompt("");
                      return;
                    }
                  }
                  // ↑ / ↓ walk through earlier questions while the box is empty or showing a recalled one.
                  if ((e.key === "ArrowUp" || e.key === "ArrowDown") && !menu && history.length && (prompt === "" || recall !== null)) {
                    e.preventDefault();
                    const next = e.key === "ArrowUp" ? Math.min((recall ?? -1) + 1, history.length - 1) : (recall ?? 0) - 1;
                    if (next < 0) {
                      setRecall(null);
                      setPrompt("");
                    } else {
                      setRecall(next);
                      setPrompt(history[next]);
                    }
                    return;
                  }
                  if (e.key === "Enter" && !e.shiftKey) {
                    e.preventDefault();
                    const text = outgoing();
                    if (running) void steerNow(text);
                    else sendText(text);
                  }
                }}
                rows={2}
                placeholder={
                  running
                    ? t("Write to the running task (Enter sends it; the agent reads it at its next step)")
                    : ready
                    ? turns.length
                      ? t("Ask a follow-up (Enter to send, @ to cite, / for commands, ↑ for the previous question, drop files here)")
                      : t("Enter a research question (Enter to send, @ to cite, / for commands, drop files here)")
                    : health?.setup ? t("Set up a model in Settings to start asking questions") : t("Agent loading, please wait…")
                }
                className="block min-h-[3.5rem] w-full resize-none bg-transparent px-1 py-1 outline-none placeholder:text-soft"
              />
              <div className="mt-2 flex flex-wrap items-center gap-2">
                <AttachMenu
                  scope={uploadScope}
                  onFiles={attachFiles}
                  onSaveSkill={onSaveSkill}
                  canSaveSkill={canSaveSkill}
                  onPickUploaded={(f) => {
                    setPicked((p) => (p.some((x) => x.kind === "file" && x.id === f.path) ? p : [...p, { kind: "file", id: f.path, label: f.name, hint: "" }]));
                    input.current?.focus();
                  }}
                />
                <ComposerOptionsMenu
                  mode={mode}
                  setTaskMode={setTaskMode}
                  delegation={delegation}
                  pickDelegation={pickDelegation}
                  delegateCount={delegateCount}
                  pickDelegateCount={pickDelegateCount}
                  running={running}
                  isFavourite={favourite.items.includes(prompt.trim())}
                  canFavourite={!!prompt.trim()}
                  onToggleFavourite={() => favourite.toggle(prompt)}
                  projectId={projectId}
                  runStyle={runStyle}
                  setRunStyle={setRunStyle}
                />
                <button
                  type="button"
                  disabled={!prompt.trim() || optimizing}
                  onClick={optimize}
                  title={t("Optimise the question: make it clearer and more specific")}
                  className="flex h-8 items-center gap-1 rounded-full border border-line px-3 text-xs text-soft hover:border-accent hover:text-accent disabled:opacity-40"
                >
                  <span aria-hidden="true">✦</span>
                  {optimizing ? t("Optimising…") : t("Optimise the question")}
                </button>
                <button
                  type="button"
                  onClick={() => {
                    const at = prompt.length;
                    setPrompt((p) => `${p}@`);
                    setMenu({ start: at, query: "", trigger: "@" });
                    input.current?.focus();
                  }}
                  title={t("@-mention tools, datasets, packages and skills the agent can use")}
                  className="flex h-8 items-center gap-1 rounded-full border border-line px-3 text-xs text-soft hover:border-accent hover:text-accent disabled:opacity-40"
                >
                  <span aria-hidden="true">@</span>
                  {t("Reference files, skills and sessions")}
                </button>
                {optimizeError && <span className="text-xs text-warn">{optimizeError}</span>}
                <div className="ml-auto flex items-center gap-2">
                  <ContextGauge turns={turns} modelKey={health ? `${health.source}:${health.model}` : "none"} />
                  <ModelPicker key={health ? `${health.source}:${health.model}` : "none"} busy={running || !!health?.busy} up />
                  {running ? (
                    <>
                      {hasText && (
                        <button
                          type="button"
                          onClick={() => void steerNow(outgoing())}
                          title={t("Send to the running task")}
                          className="grid h-9 w-9 place-items-center rounded-full bg-accent text-white dark:text-black"
                        >
                          ↑
                        </button>
                      )}
                      <button
                        type="button"
                        onClick={() => liveId && cancelTask(liveId)}
                        title={t("Stop")}
                        className="grid h-9 w-9 place-items-center rounded-full border border-warn text-warn"
                      >
                        ■
                      </button>
                    </>
                  ) : (
                    <button
                      type="button"
                      onClick={() => sendText(outgoing())}
                      disabled={!hasText || offline || drafting || !!draft || !!health?.setup}
                      title={t("Send")}
                      className="grid h-9 w-9 place-items-center rounded-full bg-accent text-white disabled:opacity-40 dark:text-black"
                    >
                      <Icon name="send" size={18} />
                    </button>
                  )}
                </div>
              </div>
            </div>
          </div>
        </div>
  );
}
