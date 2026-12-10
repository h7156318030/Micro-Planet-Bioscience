"use client";

import { useState } from "react";
import { PlanView } from "@/components/conversation/events";
import type { PlanStep } from "@/lib/api";
import { useI18n } from "@/lib/i18n";

/** The to-do list above the composer (the place the hint used to be). One line: the count, a small bar and the step now in
 *  progress, or the next one. A click opens the full list above the line. It is collapsed when the task starts. */
export function PlanStrip({ steps, live }: { steps: PlanStep[]; live: boolean }) {
  const { t } = useI18n();
  const [open, setOpen] = useState(false);
  const done = steps.filter((s) => s.status === "done").length;
  const pct = steps.length ? Math.round((done / steps.length) * 100) : 0;
  const now = steps.find((s) => s.status === "todo") ?? steps.find((s) => s.status === "failed");
  const label = now ? now.text : t("All steps done");
  return (
    <div className="mb-2 rounded-xl border border-line bg-card text-sm">
      <button
        type="button"
        aria-expanded={open}
        onClick={() => setOpen((o) => !o)}
        className="flex w-full items-center gap-3 px-3 py-2 text-left"
      >
        <span className="shrink-0 text-xs text-soft">{t("To-do")}</span>
        <span
          role="progressbar"
          aria-valuemin={0}
          aria-valuemax={steps.length}
          aria-valuenow={done}
          aria-label={t("Plan progress")}
          className="h-1.5 w-20 shrink-0 overflow-hidden rounded-full bg-codebg"
        >
          <span className="block h-full rounded-full bg-accent transition-all" style={{ width: `${pct}%` }} />
        </span>
        <span className="shrink-0 text-xs text-soft">
          {done}/{steps.length}
        </span>
        <span className="min-w-0 flex-1 truncate">{label}</span>
        <span aria-hidden="true" className="shrink-0 text-xs text-soft">
          {open ? "▴" : "▾"}
        </span>
      </button>
      {open && (
        <div className="max-h-56 overflow-y-auto border-t border-line px-3 py-2">
          <PlanView steps={steps} live={live} />
        </div>
      )}
    </div>
  );
}
