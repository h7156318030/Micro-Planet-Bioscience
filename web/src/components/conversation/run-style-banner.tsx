"use client";

import { useCallback, useEffect, useState } from "react";
import { getRunStyle, stopRunStyle, type RunStyleState } from "@/lib/api";
import { intervalLabel } from "@/lib/run-style";
import { useI18n } from "@/lib/i18n";

/** A line above the composer while the conversation has a goal or a loop: where it stands, and a Stop. Read again every few seconds while one is active. */
export function RunStyleBanner({ conversationId, refreshKey }: { conversationId: string | null; refreshKey: number }) {
  const { t } = useI18n();
  const [state, setState] = useState<RunStyleState | null>(null);
  const [hidden, setHidden] = useState<string[]>([]);

  const read = useCallback(() => {
    if (!conversationId) return setState(null);
    getRunStyle(conversationId).then(setState).catch(() => undefined);
  }, [conversationId]);

  useEffect(() => {
    const first = setTimeout(read, 0);
    return () => clearTimeout(first);
  }, [read, refreshKey]);
  const active = !!state && (state.goal?.status === "active" || state.loop?.status === "active");
  useEffect(() => {
    if (!active) return;
    const timer = setInterval(read, 6000);
    return () => clearInterval(timer);
  }, [active, read]);

  if (!conversationId || !state) return null;
  const rows: { key: string; text: string; live: boolean; kind: "goal" | "loop" }[] = [];
  const g = state.goal;
  if (g && !hidden.includes(`goal:${g.updated}`)) {
    const text =
      g.status === "active"
        ? t("Goal mode, round {r} of {n}: {goal}", { r: g.round, n: g.max_rounds, goal: g.goal.slice(0, 120) })
        : g.status === "met"
          ? t("Goal reached after {r} round(s): {goal}", { r: g.round, goal: g.goal.slice(0, 120) })
          : g.status === "exhausted"
            ? t("Goal not reached in {n} rounds. Still missing: {note}", { n: g.max_rounds, note: g.note })
            : g.status === "failed"
              ? t("Goal mode stopped: {note}", { note: g.note })
              : t("Goal mode was stopped. {note}", { note: g.note });
    rows.push({ key: `goal:${g.updated}`, text, live: g.status === "active", kind: "goal" });
  }
  const l = state.loop;
  if (l && !hidden.includes(`loop:${l.updated}`)) {
    const next = l.status === "active" ? ` · ${t("next run {time}", { time: new Date(l.next_run * 1000).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" }) })}` : "";
    const text =
      l.status === "active"
        ? t("Loop mode, every {every}: run {r} of {n}", { every: intervalLabel(l.minutes), r: l.runs, n: l.max_runs }) + next
        : l.status === "done"
          ? t("Loop finished: {n} runs, every {every}", { n: l.runs, every: intervalLabel(l.minutes) })
          : t("Loop was stopped after {n} run(s). {note}", { n: l.runs, note: l.last });
    rows.push({ key: `loop:${l.updated}`, text, live: l.status === "active", kind: "loop" });
  }
  if (rows.length === 0) return null;
  return (
    <div className="mx-auto w-full max-w-3xl space-y-1 px-4 pb-1">
      {rows.map((r) => (
        <div key={r.key} className="flex items-center gap-2 rounded-lg border border-line bg-card px-3 py-1.5 text-xs text-ink-2" role="status">
          <span aria-hidden="true" className={r.live ? "text-accent" : "text-soft"}>
            {r.kind === "goal" ? "◎" : "↻"}
          </span>
          <span className="min-w-0 flex-1 truncate" title={r.text}>
            {r.text}
          </span>
          {r.live ? (
            <button type="button" onClick={() => stopRunStyle(conversationId, r.kind).then(setState).catch(() => undefined)} className="shrink-0 rounded-md border border-line px-2 py-0.5 hover:border-accent">
              {t("Stop")}
            </button>
          ) : (
            <button type="button" aria-label={t("Close")} onClick={() => setHidden((h) => [...h, r.key])} className="shrink-0 text-soft hover:text-ink">
              ✕
            </button>
          )}
        </div>
      ))}
    </div>
  );
}
