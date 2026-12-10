"use client";

import { useState } from "react";
import { ComputePanel } from "@/components/library/compute-panel";
import { NotesPanel } from "@/components/library/notes-panel";
import { JobsPanel } from "@/components/library/jobs-panel";
import { KernelVariablesPanel } from "@/components/conversation/kernel-variables";
import { sessionDetails, type AgentEvent, type TaskRecord } from "@/lib/api";
import { useI18n } from "@/lib/i18n";

type Tab = "details" | "notes" | "jobs" | "variables" | "compute";

/** What belongs to one conversation and is not shown beside the answer: its session details (会话详情, written by the
 *  session-details model), its notes, its background jobs and the code it ran. Opened from the conversation header. Files, sources,
 *  skills and tools are in the right panel. */
export function ConversationTools({
  conversationId,
  events,
  turns,
  running,
  onClose,
}: {
  conversationId: string;
  events: AgentEvent[];
  turns: TaskRecord[];
  running: boolean;
  onClose: () => void;
}) {
  const { t } = useI18n();
  const [tab, setTab] = useState<Tab>("details");
  const [details, setDetails] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const tabs: [Tab, string][] = [
    ["details", t("Session details")],
    ["notes", t("Notes")],
    ["jobs", t("Jobs")],
    ["variables", t("Variables")],
    ["compute", t("Compute")],
  ];

  const writeDetails = async () => {
    setBusy(true);
    setError(null);
    try {
      const r = await sessionDetails(conversationId);
      setDetails(r.text || t("Nothing to summarise yet."));
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div role="dialog" aria-modal="true" aria-label={t("Session details, notes, jobs and compute")} className="fixed inset-0 z-50 grid place-items-center bg-black/30 p-4" onClick={onClose}>
      <div className="flex max-h-[80vh] w-full max-w-2xl flex-col rounded-xl border border-line bg-card shadow-xl" onClick={(e) => e.stopPropagation()}>
        <div className="flex items-start justify-between gap-3 border-b border-line px-4 py-3">
          <div role="tablist" aria-label={t("Session details, notes, jobs and compute")} className="flex flex-wrap gap-1.5 text-xs">
            {tabs.map(([id, label]) => (
              <button
                key={id}
                type="button"
                role="tab"
                aria-selected={tab === id}
                onClick={() => setTab(id)}
                className={`rounded-full border px-2.5 py-0.5 ${tab === id ? "border-accent bg-accent-soft text-accent" : "border-line text-soft hover:border-accent"}`}
              >
                {label}
              </button>
            ))}
          </div>
          <button type="button" onClick={onClose} aria-label={t("Close")} className="rounded-md px-2 text-lg leading-none text-soft hover:text-ink">
            ×
          </button>
        </div>
        <div className="min-h-0 flex-1 overflow-y-auto p-4">
          {tab === "details" && (
            <div className="space-y-3">
              <div className="flex items-center justify-between gap-3">
                <p className="text-xs text-soft">{t("A summary of this session, written by the session-details model from its questions and answers.")}</p>
                <button type="button" onClick={writeDetails} disabled={busy} className="shrink-0 rounded-md bg-accent px-3 py-1.5 text-sm text-white disabled:opacity-40 dark:text-black">
                  {busy ? t("Writing…") : details ? t("Write it again") : t("Write the session details")}
                </button>
              </div>
              {error && <div className="rounded-md bg-red-50 px-3 py-2 text-sm text-red-700">{error}</div>}
              {details && <pre className="whitespace-pre-wrap break-words rounded-md bg-paper-2 p-3 text-sm font-sans">{details}</pre>}
            </div>
          )}
          {tab === "notes" && <NotesPanel conversationId={conversationId} />}
          {tab === "jobs" && <JobsPanel conversationId={conversationId} />}
          {tab === "variables" && <KernelVariablesPanel conversationId={conversationId} active={running} />}
          {tab === "compute" && <ComputePanel events={events} turns={turns} running={running} />}
        </div>
      </div>
    </div>
  );
}
