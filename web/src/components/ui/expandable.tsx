"use client";

import { useEffect, useState, type ReactNode } from "react";
import { useI18n } from "@/lib/i18n";

/** How much room a reading area takes: where it sits, wider, or the whole window. */
export type Size = "normal" | "wide" | "full";

/**
 * Escape leaves the full window first. The listener runs before the page's other Escape handlers (a file preview closes itself on Escape), so leaving the
 * full window never closes the file being read.
 */
export function useLeaveFull(full: boolean, leave: () => void) {
  useEffect(() => {
    if (!full) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key !== "Escape") return;
      e.preventDefault();
      e.stopPropagation();
      leave();
    };
    window.addEventListener("keydown", onKey, true);
    return () => window.removeEventListener("keydown", onKey, true);
  }, [full, leave]);
}

/** A box that can be read in the whole window: a button in its corner makes it fill the window and back (Escape too). The content is not reloaded. */
export function Expandable({ label, className = "", children }: { label: string; className?: string; children: (full: boolean) => ReactNode }) {
  const { t } = useI18n();
  const [full, setFull] = useState(false);
  useLeaveFull(full, () => setFull(false));
  return (
    <div className={full ? "fixed inset-0 z-[70] flex flex-col bg-panel p-2" : `flex flex-col ${className}`} role={full ? "dialog" : undefined} aria-label={label}>
      <div className="flex shrink-0 items-center justify-between gap-2 pb-1">
        <span className="min-w-0 truncate text-xs text-soft">{full ? label : ""}</span>
        <button type="button" onClick={() => setFull((v) => !v)} aria-pressed={full} className="shrink-0 rounded-md border border-line bg-card px-2.5 py-1 text-xs hover:border-accent">
          {full ? t("Leave full screen") : `⛶ ${t("Full screen")}`}
        </button>
      </div>
      <div className="min-h-0 flex-1">{children(full)}</div>
    </div>
  );
}
