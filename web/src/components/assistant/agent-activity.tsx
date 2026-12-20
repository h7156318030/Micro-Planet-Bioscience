"use client";

import { useCallback, useEffect, useState } from "react";
import { ChatMarkdown } from "@/components/ui/markdown";
import { getAgentActivity, getAgentActivityItem, type AgentActivity, type AgentActivityDetail, type AgentActivityItem } from "@/lib/api";
import {
  getSessionBridge,
  scanWatchers,
  sendAssistantHandoff,
  type AssistantHandoffPayload,
  type SessionBridgeSnapshot,
  type WatcherSuggestionCard,
} from "@/lib/api/proactive-v2";
import { useI18n } from "@/lib/i18n";

/** The names the agent's background jobs and commands go by (the names the server sends). */
const JOB_LABEL: Record<string, string> = {
  watch: "Question watch",
  files: "File index",
  reading: "Reading plan",
  experience: "Project lessons",
  progress: "Progress report",
  digest: "Literature digest",
  review: "Low-rating review",
  prepare: "Preparation",
  learn: "Learning",
  dream: "Memory tidy",
  brief: "Morning brief",
  dates: "Dates in messages",
  monitor: "Task monitor",
  command: "Command",
};

const STATE_LABEL: Record<string, string> = { running: "Running", queued: "Queued" };

/** A task with no new step for this long is shown as quiet (the monitor reports the same after ten minutes). */
const QUIET_S = 600;

type T = (s: string, v?: Record<string, string | number>) => string;

/**
 * The work the proactive agent is doing right now, folded under the chat: the tasks that are running or queued, with their progress, and
 * the background jobs and commands it is running, plus Workspace Bridge context, handoff trigger, and folder watcher scan.
 */
export function AgentActivitySection({ projectId }: { projectId: string }) {
  const { t } = useI18n();
  const [open, setOpen] = useState(false);
  const [data, setData] = useState<AgentActivity | null>(null);
  const [picked, setPicked] = useState<{ id: string; kind: "task" | "job" } | null>(null);
  const [detail, setDetail] = useState<AgentActivityDetail | null>(null);
  const [error, setError] = useState<string | null>(null);

  // M5: Live Session Bridge, Handoff, and Folder Watchers
  const [bridge, setBridge] = useState<SessionBridgeSnapshot | null>(null);
  const [bridgeOpen, setBridgeOpen] = useState(false);
  const [handoffOpen, setHandoffOpen] = useState(false);
  const [handoffPrompt, setHandoffPrompt] = useState("");
  const [handoffTarget, setHandoffTarget] = useState<"workspace" | "draft_propose">("workspace");
  const [pendingHandoff, setPendingHandoff] = useState<AssistantHandoffPayload | null>(null);
  const [handoffBusy, setHandoffBusy] = useState(false);
  const [handoffStatus, setHandoffStatus] = useState<string | null>(null);

  const [scanning, setScanning] = useState(false);
  const [scanSummary, setScanSummary] = useState<string | null>(null);
  const [suggestions, setSuggestions] = useState<WatcherSuggestionCard[]>([]);

  const loadBridge = useCallback(() => {
    getSessionBridge(projectId === "quick" ? undefined : projectId)
      .then((res) => setBridge(res.snapshot))
      .catch(() => {});
  }, [projectId]);

  // Every five seconds while the list is open, every fifteen seconds while it is folded.
  useEffect(() => {
    let alive = true;
    const load = () => {
      getAgentActivity(projectId)
        .then((d) => alive && setData(d))
        .catch((e) => alive && setError(e instanceof Error ? e.message : String(e)));
      if (alive) loadBridge();
    };
    load();
    const id = setInterval(load, open ? 5000 : 15000);
    return () => {
      alive = false;
      clearInterval(id);
    };
  }, [projectId, open, loadBridge]);

  // The open item is read again with the list, so a running task shows its progress as it goes.
  useEffect(() => {
    if (!picked) return;
    getAgentActivityItem(projectId, picked.kind, picked.id)
      .then(setDetail)
      .catch(() => setDetail(null));
  }, [data, picked, projectId]);

  const pick = (item: AgentActivityItem) => {
    if (picked?.id === item.id) {
      setPicked(null);
      setDetail(null);
      return;
    }
    setPicked({ id: item.id, kind: item.kind });
    setDetail(null);
  };

  const submitHandoff = async (confirmed = false) => {
    const prompt = (confirmed && pendingHandoff ? pendingHandoff.prompt : handoffPrompt).trim();
    const target = confirmed && pendingHandoff ? pendingHandoff.target : handoffTarget;
    if (!prompt) return;
    setHandoffBusy(true);
    setHandoffStatus(null);
    setError(null);
    try {
      const res = await sendAssistantHandoff({
        prompt,
        target,
        project_id: projectId === "quick" ? null : projectId,
        confirmed,
      });
      if (res.handoff.requires_approval && !confirmed) {
        setPendingHandoff(res.handoff);
      } else {
        setPendingHandoff(null);
        setHandoffPrompt("");
        setHandoffOpen(false);
        setHandoffStatus(res.draft?.text || t("Sent to workspace"));
      }
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setHandoffBusy(false);
    }
  };

  const triggerScan = async () => {
    setScanning(true);
    setScanSummary(null);
    setError(null);
    try {
      const res = await scanWatchers();
      setSuggestions(res.suggestions);
      setScanSummary(
        res.count > 0
          ? t("{n} new research file alert(s)", { n: res.count })
          : t("Scanned {n} folder(s): no new files", { n: res.watched_folders }),
      );
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setScanning(false);
    }
  };

  const confirmSuggestion = async (card: WatcherSuggestionCard, idx: number) => {
    setHandoffBusy(true);
    try {
      await sendAssistantHandoff({
        prompt: `Index and summarize newly detected files in ${card.folder_name || card.folder_path || "library"}: ${card.files.join(", ")}`,
        target: "workspace",
        project_id: projectId === "quick" ? null : projectId,
        confirmed: true,
      });
      setSuggestions((prev) => prev.filter((_, i) => i !== idx));
      setHandoffStatus(t("Queued watcher task for {name}", { name: card.folder_name || "folder" }));
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setHandoffBusy(false);
    }
  };

  const running = data?.running ?? 0;
  const bridgeCount =
    (bridge?.recent_conversations.length ?? 0) +
    (bridge?.recent_artifacts.length ?? 0) +
    (bridge?.active_memory_notes.length ?? 0);

  return (
    <div className="space-y-2 border-t border-line px-3 py-2">
      <div className="flex flex-wrap items-center justify-between gap-1.5">
        <button
          type="button"
          onClick={() => setOpen((o) => !o)}
          aria-expanded={open}
          className="flex items-center gap-1.5 text-xs text-soft hover:text-ink"
        >
          <span>
            {open ? "▾" : "▸"} {t("Background activity")}
          </span>
          <span>· {running > 0 ? t("{n} active", { n: running }) : t("Nothing active")}</span>
        </button>

        <div className="flex flex-wrap items-center gap-1.5">
          {bridge && (
            <button
              type="button"
              onClick={() => setBridgeOpen((v) => !v)}
              aria-expanded={bridgeOpen}
              className="rounded-full border border-line bg-surface px-2 py-0.5 text-[11px] text-soft hover:border-accent hover:text-ink"
              title={t("Live Workspace Bridge")}
            >
              {t("Bridge")}: {bridge.project_id || t("Quick tasks")} ({bridgeCount})
            </button>
          )}
          <button
            type="button"
            onClick={() => {
              setHandoffOpen((v) => !v);
              setPendingHandoff(null);
            }}
            aria-expanded={handoffOpen}
            className="rounded-md border border-line bg-card px-2 py-0.5 text-[11px] text-ink hover:border-accent"
          >
            {t("Send to Workspace")}
          </button>
          <button
            type="button"
            onClick={() => void triggerScan()}
            disabled={scanning}
            className="rounded-md border border-line bg-card px-2 py-0.5 text-[11px] text-ink hover:border-accent disabled:opacity-50"
          >
            {scanning ? t("Scanning…") : t("Scan folders")}
          </button>
        </div>
      </div>

      {bridgeOpen && bridge && (
        <div className="space-y-1 rounded-lg border border-line bg-surface p-2 text-[11px] text-soft">
          <p className="font-medium text-ink">
            {t("Workspace Bridge")} · {bridge.project_id || t("Quick tasks")}
          </p>
          {bridge.recent_conversations.length > 0 && (
            <p className="truncate">
              {t("Recent tasks")}: {bridge.recent_conversations.map((c) => c.title).join(" · ")}
            </p>
          )}
          {bridge.recent_artifacts.length > 0 && (
            <p className="truncate">
              {t("Artifacts")}: {bridge.recent_artifacts.slice(0, 4).join(", ")}
            </p>
          )}
          {bridge.active_memory_notes.length > 0 && (
            <p className="truncate">
              {t("Active notes")}: {bridge.active_memory_notes.length}
            </p>
          )}
        </div>
      )}

      {handoffOpen && (
        <div className="space-y-2 rounded-lg border border-line bg-surface p-2 text-xs">
          <textarea
            value={handoffPrompt}
            onChange={(e) => setHandoffPrompt(e.target.value)}
            rows={2}
            placeholder={t("Describe what to hand off to the workspace or draft queue…")}
            className="w-full rounded-md border border-line bg-paper px-2 py-1 text-xs outline-none focus:border-accent"
          />
          <div className="flex flex-wrap items-center justify-between gap-2">
            <select
              value={handoffTarget}
              onChange={(e) => setHandoffTarget(e.target.value as "workspace" | "draft_propose")}
              aria-label={t("Handoff target")}
              className="rounded-md border border-line bg-paper px-2 py-1 text-[11px]"
            >
              <option value="workspace">{t("Workspace task")}</option>
              <option value="draft_propose">{t("Draft proposal (ask first)")}</option>
            </select>
            <button
              type="button"
              onClick={() => void submitHandoff(false)}
              disabled={handoffBusy || !handoffPrompt.trim()}
              className="rounded-md bg-accent px-2.5 py-1 text-[11px] text-white disabled:opacity-40 dark:text-black"
            >
              {handoffBusy ? t("Sending…") : t("Send")}
            </button>
          </div>
          {pendingHandoff && (
            <div className="space-y-1.5 rounded-md border border-warn/40 bg-card p-2 text-[11px]">
              <p className="font-medium text-ink">{t("Confirm outbound handoff?")}</p>
              <p className="text-soft">{pendingHandoff.prompt}</p>
              <div className="flex gap-2">
                <button
                  type="button"
                  onClick={() => void submitHandoff(true)}
                  disabled={handoffBusy}
                  className="rounded bg-accent px-2 py-0.5 text-white dark:text-black"
                >
                  {t("Confirm")}
                </button>
                <button
                  type="button"
                  onClick={() => setPendingHandoff(null)}
                  className="rounded border border-line px-2 py-0.5 text-soft hover:text-ink"
                >
                  {t("Cancel")}
                </button>
              </div>
            </div>
          )}
        </div>
      )}

      {handoffStatus && <p className="text-[11px] text-accent">{handoffStatus}</p>}
      {scanSummary && <p className="text-[11px] text-soft">{scanSummary}</p>}

      {suggestions.length > 0 && (
        <ul className="space-y-1.5">
          {suggestions.map((card, idx) => (
            <li key={card.fingerprint || `${card.title}-${idx}`} className="rounded-lg border border-line bg-surface p-2 text-xs">
              <p className="font-medium text-ink">{card.title}</p>
              <p className="mt-0.5 text-[11px] text-soft">{card.summary}</p>
              <div className="mt-1.5 flex flex-wrap gap-1.5">
                <button
                  type="button"
                  onClick={() => void confirmSuggestion(card, idx)}
                  disabled={handoffBusy}
                  className="rounded bg-accent px-2 py-0.5 text-[11px] text-white disabled:opacity-50 dark:text-black"
                >
                  {t("Confirm")}
                </button>
                <button
                  type="button"
                  onClick={() => setSuggestions((prev) => prev.filter((_, i) => i !== idx))}
                  className="rounded border border-line px-2 py-0.5 text-[11px] text-soft hover:text-ink"
                >
                  {t("Dismiss")}
                </button>
              </div>
            </li>
          ))}
        </ul>
      )}

      {open && (
        <ul className="mt-2 max-h-64 space-y-0.5 overflow-y-auto pb-1">
          {error && <li className="text-xs text-warn">{error}</li>}
          {data && data.items.length === 0 && <li className="px-2 text-xs text-soft">{t("Nothing active now.")}</li>}
          {data?.items.map((item) => (
            <li key={`${item.kind}-${item.id}`}>
              <button type="button" onClick={() => pick(item)} className="flex w-full items-start gap-2 rounded-md px-2 py-1 text-left text-xs hover:bg-paper-2">
                <span className="mt-1 size-1.5 shrink-0 animate-pulse rounded-full bg-accent" aria-hidden="true" />
                <span className="min-w-0 flex-1">
                  <span className="block truncate">{item.kind === "job" ? t(JOB_LABEL[item.source ?? ""] ?? item.title) : item.title}</span>
                  <span className={`block truncate ${item.kind === "task" && (item.progress?.quiet_s ?? 0) >= QUIET_S ? "text-warn" : "text-soft"}`}>
                    <Summary item={item} t={t} />
                  </span>
                </span>
              </button>
              {picked?.id === item.id && <DetailView detail={detail} t={t} />}
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

/** One line under an item: a task's steps and last step, and how long it has been quiet; a job's running time. */
function Summary({ item, t }: { item: AgentActivityItem; t: T }) {
  if (item.kind === "job") return <>{t("Running for {n} s", { n: item.elapsed ?? 0 })}</>;
  const p = item.progress;
  if (!p) return <>{t(STATE_LABEL[item.state] ?? item.state)}</>;
  const last = [p.last_type, p.last_text].filter(Boolean).join(" ");
  const quietMin = Math.floor(p.quiet_s / 60);
  return (
    <>
      {t("{n} steps so far", { n: p.steps })}
      {last ? ` · ${t("Last: {step}", { step: last })}` : ""}
      {p.quiet_s >= QUIET_S ? ` · ${t("No new step for {n} min", { n: quietMin })}` : ""}
      {item.intervention?.nudge_sent ? ` · ${t("Reminder sent")}` : ""}
      {item.intervention?.proposed ? ` · ${t("Waiting for your yes to restart")}` : ""}
    </>
  );
}

/** One item in detail: a task's steps, counts and its answer once it has ended, or a job's details. */
function DetailView({ detail, t }: { detail: AgentActivityDetail | null; t: T }) {
  if (!detail) return <p className="mx-2 my-1 text-xs text-soft">{t("Loading…")}</p>;
  if (detail.kind === "job") {
    return (
      <div className="mx-2 my-1 space-y-1 rounded-md border border-line bg-card p-2 text-xs">
        <p className="text-soft">
          {t(JOB_LABEL[detail.source] ?? detail.title)} · {t("Running for {n} s", { n: detail.elapsed })}
        </p>
      </div>
    );
  }
  const p = detail.progress;
  return (
    <div className="mx-2 my-1 space-y-2 rounded-md border border-line bg-card p-2 text-xs">
      <p className="text-soft">
        {t(STATE_LABEL[detail.state] ?? detail.state)} · {t("{n} steps", { n: detail.counts.steps })} · {t("{n} tool calls", { n: detail.counts.tools })} ·{" "}
        {t("{n} code runs", { n: detail.counts.code })}
      </p>
      {p && p.quiet_s >= QUIET_S && <p className="text-warn">{t("No new step for {n} min", { n: Math.floor(p.quiet_s / 60) })}</p>}
      {detail.recent.length > 0 && (
        <ul className="space-y-0.5 text-soft">
          {detail.recent.map((s, i) => (
            <li key={i} className="truncate">
              <span className="text-ink">{s.type}</span> {s.text}
            </li>
          ))}
        </ul>
      )}
      {detail.answer && (
        <div className="border-t border-line pt-2">
          <ChatMarkdown>{detail.answer}</ChatMarkdown>
        </div>
      )}
      <a href={`/?open=${encodeURIComponent(detail.conversation_id)}`} className="inline-block text-accent hover:underline">
        {t("Open the task")}
      </a>
    </div>
  );
}
