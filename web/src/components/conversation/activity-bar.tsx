"use client";

import { useCallback, useEffect, useState } from "react";
import { listBackgroundJobs, stopBackgroundJob, type BackgroundJob } from "@/lib/api";
import { useI18n } from "@/lib/i18n";
import { activitySummary, since, type RunningAgent } from "@/lib/activity";

/** What is going on beside the conversation, in one line above the composer: the sub-agents working and the background jobs running, opened on request (each with how long it has
 *  run; a job can be stopped). Nothing shows when nothing runs. A job that ended is part of the steps, not a notice over the page; only a failed one stays until it is dismissed. */
export function ActivityBar({ conversationId, taskRunning, refreshKey, agents }: { conversationId: string | null; taskRunning: boolean; refreshKey: number; agents: RunningAgent[] }) {
  const { t } = useI18n();
  const [jobs, setJobs] = useState<BackgroundJob[]>([]);
  const [hidden, setHidden] = useState<string[]>([]);
  const [open, setOpen] = useState(false);
  const [now, setNow] = useState(0); // set after the first render: the clock is not part of the server's page

  const read = useCallback(() => {
    if (!conversationId) return setJobs([]);
    listBackgroundJobs(conversationId)
      .then((r) => {
        setJobs(r.jobs);
        setNow(Date.now() / 1000);
      })
      .catch(() => undefined);
  }, [conversationId]);

  useEffect(() => {
    const first = setTimeout(read, 0);
    return () => clearTimeout(first);
  }, [read, refreshKey]);
  const live = jobs.some((j) => j.status === "running");
  useEffect(() => {
    if (!live && !taskRunning) return;
    const timer = setInterval(read, 5000);
    return () => clearInterval(timer);
  }, [live, taskRunning, read]);
  useEffect(() => {
    if (!agents.length) return;
    const timer = setInterval(() => setNow(Date.now() / 1000), 1000);
    return () => clearInterval(timer);
  }, [agents.length]);

  const { running, failed } = activitySummary(jobs, hidden, now);
  if (!conversationId || (!running.length && !failed.length && !agents.length)) return null;
  const parts = [
    agents.length ? t("{n} sub-agents working", { n: agents.length }) : "",
    running.length ? t("{n} background jobs running", { n: running.length }) : "",
    failed.length ? t("{n} background jobs failed", { n: failed.length }) : "",
  ].filter(Boolean);
  const row = "flex items-center gap-2 px-3 py-1.5";
  return (
    <div className="mx-auto w-full max-w-3xl px-4 pb-1 text-xs text-ink-2">
      <div className="inline-block max-w-full rounded-lg border border-line bg-card align-bottom">
        <button type="button" onClick={() => setOpen((o) => !o)} aria-expanded={open} className={`${row} w-full text-left hover:text-ink`}>
          {(agents.length > 0 || running.length > 0) && <span className="pulse inline-block h-1.5 w-1.5 shrink-0 rounded-full bg-accent" aria-hidden="true" />}
          <span role="status" className={`min-w-0 truncate ${failed.length && !running.length && !agents.length ? "text-warn" : ""}`}>
            {parts.join(" · ")}
          </span>
          <span className={`shrink-0 text-soft transition-transform ${open ? "rotate-180" : ""}`} aria-hidden="true">
            ⌃
          </span>
        </button>
        {open && (
          <ul className="max-h-48 min-w-72 divide-y divide-line overflow-y-auto border-t border-line">
            {agents.map((a) => (
              <li key={a.id} className={row}>
                <span className="shrink-0 rounded bg-accent-soft px-1.5 text-accent">{t("Sub-agent")}</span>
                <span className="min-w-0 flex-1 truncate">{a.title}</span>
                <span className="shrink-0 text-soft">{since(a.started, now)}</span>
              </li>
            ))}
            {[...running, ...failed].map((j) => (
              <li key={j.id} className={row} title={j.tail || undefined}>
                <span className={`shrink-0 rounded bg-codebg px-1.5 ${j.status === "failed" ? "text-warn" : ""}`}>{t("Background job")}</span>
                <span className="min-w-0 flex-1 truncate">{j.title}</span>
                {j.status === "running" ? (
                  <>
                    <span className="shrink-0 text-soft">{since(j.started, now)}</span>
                    <button type="button" onClick={() => stopBackgroundJob(j.id).then(read).catch(() => undefined)} className="shrink-0 rounded-md border border-line px-2 hover:border-accent">
                      {t("Stop")}
                    </button>
                  </>
                ) : (
                  <>
                    <span className="shrink-0 text-warn">{t("failed (exit code {n})", { n: j.exit ?? "?" })}</span>
                    <button type="button" aria-label={t("Close")} onClick={() => setHidden((h) => [...h, j.id])} className="shrink-0 text-soft hover:text-ink">
                      ✕
                    </button>
                  </>
                )}
              </li>
            ))}
          </ul>
        )}
      </div>
    </div>
  );
}
