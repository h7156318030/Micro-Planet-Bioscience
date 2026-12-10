"use client";

import { useEffect, useRef, useState } from "react";
import { useI18n } from "@/lib/i18n";

export type MoreItem = { id: string; label: string; run: () => void; disabled?: boolean; hidden?: boolean; divider?: boolean };

/** The "···" button of a session: what can be done with it, in one short list (rename, pin, the research film, share, replay, archive). The Session menu in the menu bar has the same
 *  things; this one is where the person is looking. */
export function SessionMoreMenu({ items }: { items: MoreItem[] }) {
  const { t } = useI18n();
  const [open, setOpen] = useState(false);
  const box = useRef<HTMLSpanElement>(null);
  useEffect(() => {
    if (!open) return;
    const onDown = (e: MouseEvent) => {
      if (box.current && !box.current.contains(e.target as Node)) setOpen(false);
    };
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") setOpen(false);
    };
    document.addEventListener("mousedown", onDown);
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("mousedown", onDown);
      document.removeEventListener("keydown", onKey);
    };
  }, [open]);
  const shown = items.filter((i) => !i.hidden);
  if (shown.length === 0) return null;
  return (
    <span ref={box} className="relative inline-block">
      <button
        type="button"
        onClick={() => setOpen((o) => !o)}
        aria-haspopup="menu"
        aria-expanded={open}
        aria-label={t("More actions for this session")}
        title={t("More actions for this session")}
        className={`grid size-7 place-items-center rounded-md text-soft hover:bg-card hover:text-ink ${open ? "bg-card text-ink" : ""}`}
      >
        <span aria-hidden="true" className="text-base leading-none">
          ···
        </span>
      </button>
      {open && (
        <div role="menu" className="absolute right-0 top-full z-30 mt-1 w-52 rounded-xl border border-line bg-card p-1 shadow-xl">
          {shown.map((i) => (
            <div key={i.id}>
              {i.divider && <div className="my-1 border-t border-line" />}
              <button
                type="button"
                role="menuitem"
                disabled={i.disabled}
                onClick={() => {
                  setOpen(false);
                  i.run();
                }}
                className="block w-full rounded-lg px-3 py-1.5 text-left text-sm text-ink hover:bg-accent-soft disabled:opacity-40 disabled:hover:bg-transparent"
              >
                {i.label}
              </button>
            </div>
          ))}
        </div>
      )}
    </span>
  );
}
