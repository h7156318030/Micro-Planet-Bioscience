"use client";

import { useEffect, useRef, useState } from "react";
import type { AssistantMessage } from "@/lib/api";
import { spokenReport } from "@/lib/voice-io";

const RUNNING = ["running", "queued"];
const WAIT_FOR_REPORT_MS = 30000; // how long a finished task waits for the agent's own report (one model call; a real run needed more than 7 s) before the plain lead of the answer is read instead

/**
 * Reads a finished task out when the person is listening (a voice conversation is on, or replies are read aloud). A task the agent started, seen running in this window, is reported
 * once when it ends, with what the agent said about it: its second-pass summary (task.summary; see biomni_ui/agent/assist.report), never the answer read out. The summary comes a
 * moment after the task ends, so the report waits a few seconds for it, then falls back to the plain lead of the answer. Nothing is read while `active` is false, and a task
 * that ended meanwhile is read when it turns true again (until it is, it counts as not yet reported).
 */
export function useSpokenTaskReports(messages: AssistantMessage[], active: boolean, say: (text: string) => void) {
  const watched = useRef<Set<string>>(new Set());
  const reported = useRef<Set<string>>(new Set());
  const endedAt = useRef<Map<string, number>>(new Map());
  const sayRef = useRef(say);
  const [tick, setTick] = useState(0);
  useEffect(() => {
    sayRef.current = say;
  });
  useEffect(() => {
    let later = false;
    const now = Date.now();
    for (const m of messages) {
      const task = m.meta?.task;
      if (!task) continue;
      if (RUNNING.includes(task.state)) {
        watched.current.add(task.id);
        continue;
      }
      if (!watched.current.has(task.id) || reported.current.has(task.id) || !active) continue;
      const first = endedAt.current.get(task.id) ?? now;
      endedAt.current.set(task.id, first);
      if (task.summary_by !== "model" && now - first < WAIT_FOR_REPORT_MS) {
        later = true; // the agent's own report is still being written
        continue;
      }
      reported.current.add(task.id);
      sayRef.current(spokenReport(task.summary || task.answer || "", m.meta?.title ?? "", 420));
    }
    if (!later) return;
    const timer = window.setTimeout(() => setTick((n) => n + 1), 1000);
    return () => window.clearTimeout(timer);
  }, [messages, active, tick]);
}
