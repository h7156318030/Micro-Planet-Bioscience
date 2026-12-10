"use client";

import { useRef, useState, type PointerEvent as ReactPointerEvent, type ReactNode } from "react";
import { STORAGE_KEY, dragSize, parseSize, stepSize, type Size } from "@/lib/preview-size";
import { useI18n } from "@/lib/i18n";

const btn = "grid size-7 place-items-center rounded-md text-soft hover:bg-card hover:text-ink disabled:opacity-30";

const screenSize = (): Size => ({ w: window.innerWidth, h: window.innerHeight });

function savedSize(): Size | null {
  try {
    return parseSize(localStorage.getItem(STORAGE_KEY));
  } catch {
    return null; // storage is blocked: the window just opens at its usual size
  }
}

/**
 * The window a file is previewed in: the file's name and a close button on top, the file in the middle, and the controls at the bottom: previous and next file (with the count),
 * smaller and larger, full screen, and the actions (download). The size can be changed with the buttons or by dragging the corner, and is remembered. In full screen the window
 * fills the page; Esc leaves full screen first (the page decides what Esc does next, see `full`). The file shown must fill the middle area (h-full), not set a height of its own.
 */
export function PreviewFrame({
  title,
  onClose,
  full,
  onFull,
  nav,
  actions,
  children,
}: {
  title: string;
  onClose: () => void;
  full: boolean;
  onFull: (v: boolean) => void;
  nav?: { index: number; total: number; onPrev: () => void; onNext: () => void };
  actions?: ReactNode;
  children: ReactNode;
}) {
  const { t } = useI18n();
  const box = useRef<HTMLDivElement>(null);
  const [size, setSize] = useState<Size | null>(() => (typeof window === "undefined" ? null : savedSize()));

  const keep = (next: Size | null) => {
    setSize(next);
    try {
      if (next) localStorage.setItem(STORAGE_KEY, JSON.stringify(next));
      else localStorage.removeItem(STORAGE_KEY);
    } catch {
      // not kept; the size still applies to this window
    }
  };
  const current = (): Size => {
    const r = box.current?.getBoundingClientRect();
    return r ? { w: r.width, h: r.height } : { w: 896, h: Math.round(window.innerHeight * 0.8) };
  };
  const step = (direction: 1 | -1) => keep(stepSize(current(), direction, screenSize()));

  // dragging the corner: the window is centred, so the pointer moves each edge by half (see dragSize)
  const drag = (e: ReactPointerEvent<HTMLButtonElement>) => {
    e.preventDefault();
    const start = current();
    const x0 = e.clientX;
    const y0 = e.clientY;
    let last: Size = start;
    const move = (ev: PointerEvent) => {
      last = dragSize(start, ev.clientX - x0, ev.clientY - y0, screenSize());
      setSize(last);
    };
    const up = () => {
      window.removeEventListener("pointermove", move);
      window.removeEventListener("pointerup", up);
      keep(last);
    };
    window.addEventListener("pointermove", move);
    window.addEventListener("pointerup", up);
  };

  return (
    <div role="dialog" aria-modal="true" aria-label={title} className={`fixed inset-0 z-40 grid place-items-center bg-black/50 ${full ? "" : "p-4"}`} onClick={() => (full ? undefined : onClose())}>
      <div
        ref={box}
        style={!full && size ? { width: size.w, height: size.h } : undefined}
        className={`relative flex flex-col overflow-hidden border border-line bg-panel shadow-2xl ${full ? "h-full w-full rounded-none" : `rounded-xl ${size ? "" : "h-[80vh] w-full max-w-4xl"}`}`}
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex items-center justify-between gap-3 border-b border-line px-4 py-2 text-sm">
          <span className="truncate font-medium" title={title}>
            {title}
          </span>
          <button type="button" onClick={onClose} aria-label={t("Close")} title={t("Close (Esc)")} className={btn}>
            ✕
          </button>
        </div>

        <div className="min-h-0 flex-1 overflow-auto bg-paper-2 p-3">{children}</div>

        <div role="toolbar" aria-label={t("Preview controls")} className="flex flex-wrap items-center gap-x-3 gap-y-1 border-t border-line px-3 py-1.5 text-sm">
          {nav && nav.total > 1 && (
            <span className="flex items-center gap-1">
              <button type="button" disabled={nav.index <= 0} onClick={nav.onPrev} aria-label={t("Previous")} title={t("Previous (↑)")} className={btn}>
                ↑
              </button>
              <span className="min-w-[4.5rem] text-center text-xs text-soft">
                {nav.index + 1} / {nav.total}
              </span>
              <button type="button" disabled={nav.index >= nav.total - 1} onClick={nav.onNext} aria-label={t("Next")} title={t("Next (↓)")} className={btn}>
                ↓
              </button>
            </span>
          )}
          <span className="ml-auto flex items-center gap-1">
            {!full && (
              <>
                <button type="button" onClick={() => step(-1)} aria-label={t("Smaller")} title={t("Smaller")} className={btn}>
                  −
                </button>
                <button type="button" onClick={() => step(1)} aria-label={t("Larger")} title={t("Larger")} className={btn}>
                  +
                </button>
                {size && (
                  <button type="button" onClick={() => keep(null)} className="rounded-md px-2 py-1 text-xs text-soft hover:bg-card hover:text-ink" title={t("Back to the usual size")}>
                    {t("Reset size")}
                  </button>
                )}
              </>
            )}
            <button type="button" onClick={() => onFull(!full)} aria-pressed={full} aria-label={full ? t("Leave full screen") : t("Full screen")} title={full ? t("Leave full screen (Esc)") : t("Full screen")} className={btn}>
              {full ? "⤡" : "⤢"}
            </button>
            {actions}
          </span>
        </div>

        {!full && (
          <button
            type="button"
            onPointerDown={drag}
            aria-label={t("Drag to change the size")}
            title={t("Drag to change the size")}
            className="absolute bottom-0 right-0 size-4 cursor-nwse-resize text-soft/60 hover:text-ink"
          >
            <svg viewBox="0 0 16 16" className="size-4" aria-hidden="true">
              <path d="M14 6 6 14M14 10l-4 4M14 2 2 14" stroke="currentColor" strokeWidth="1.2" fill="none" strokeLinecap="round" />
            </svg>
          </button>
        )}
      </div>
    </div>
  );
}
