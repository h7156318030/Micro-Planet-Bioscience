"use client";

import { useEffect, useMemo, useState, type RefObject } from "react";
import type { TaskRecord } from "@/lib/api";
import { useI18n } from "@/lib/i18n";
import { MAX_TICKS, activeTurnId, railTurns } from "@/lib/message-rail";

/**
 * A quick locator on the right edge of the conversation: one short bar per message (the one being read is longer), a card with the question and
 * the start of the answer on hover, a click goes to the message. It sits on the right, in the free margin, and shows from two messages on.
 */
export function MessageRail({ turns, scroller, onJump }: { turns: TaskRecord[]; scroller: RefObject<HTMLDivElement | null>; onJump: (id: string) => void }) {
  const { t } = useI18n();
  const rows = useMemo(() => railTurns(turns).slice(-MAX_TICKS), [turns]);
  const [active, setActive] = useState<string | null>(null);
  const [hover, setHover] = useState<string | null>(null);

  useEffect(() => {
    const el = scroller.current;
    if (!el) return;
    const read = () => {
      const base = el.getBoundingClientRect().top;
      const tops = [...el.querySelectorAll<HTMLElement>("[data-turn]")].map((n) => ({ id: n.dataset.turn || "", top: n.getBoundingClientRect().top - base }));
      setActive(activeTurnId(tops.filter((x) => x.id), 120));
    };
    read();
    el.addEventListener("scroll", read, { passive: true });
    const timer = setInterval(read, 1500); // content that grows (a running task) moves the turns without a scroll
    return () => {
      el.removeEventListener("scroll", read);
      clearInterval(timer);
    };
  }, [scroller, rows.length]);

  if (rows.length < 2) return null;
  const shown = rows.find((r) => r.id === hover);
  return (
    <nav aria-label={t("Messages in this conversation")} className="pointer-events-none sticky top-0 z-10 h-0">
      <div className="pointer-events-auto absolute right-[-6px] top-[clamp(8px,18vh,200px)] flex flex-col items-end" onMouseLeave={() => setHover(null)}>
        {rows.map((r) => (
          <button
            key={r.id}
            type="button"
            aria-label={r.title || t("Jump to message")}
            aria-current={active === r.id ? "true" : undefined}
            onMouseEnter={() => setHover(r.id)}
            onFocus={() => setHover(r.id)}
            onBlur={() => setHover(null)}
            onClick={() => onJump(r.id)}
            className="group flex h-[9px] w-6 items-center justify-end"
          >
            <span className={`block h-px rounded-full transition-all ${active === r.id ? "w-6 bg-ink" : "w-3.5 bg-soft/60 group-hover:w-5 group-hover:bg-ink"}`} />
          </button>
        ))}
        {shown && (
          <div role="tooltip" style={{ top: Math.max(0, rows.indexOf(shown) * 9 - 6) }} className="pointer-events-none absolute right-8 z-20 w-64 rounded-xl border border-line bg-panel p-3 text-left shadow-lg">
            <p className="line-clamp-2 text-sm font-semibold">{shown.title || t("Message")}</p>
            {shown.snippet && <p className="mt-1 line-clamp-3 text-xs text-soft">{shown.snippet}</p>}
          </div>
        )}
      </div>
    </nav>
  );
}
