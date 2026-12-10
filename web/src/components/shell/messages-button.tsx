"use client";

import { useEffect, useRef, useState } from "react";
import { setUnread, type ConversationSummary } from "@/lib/api";
import { Icon } from "@/components/ui/icon";
import { useI18n } from "@/lib/i18n";
import { countUnread, messageRows } from "@/lib/unread";
import { relativeTime } from "@/lib/time";

/**
 * The messages list (AIPOCH's bell): the sessions with a new answer first, each with its age, and "Mark all as seen".
 * Opening a row goes to that session, which clears its mark. `header` sits in the home's top bar; `nav` is a row of the sidebar.
 */
export function MessagesButton({
  convs,
  onOpen,
  onChanged,
  variant,
}: {
  convs: ConversationSummary[];
  onOpen: (id: string) => void | Promise<void>;
  /** Called after the marks are cleared, so the list is read again. */
  onChanged?: () => void;
  variant: "header" | "nav";
}) {
  const { t } = useI18n();
  const [open, setOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  const wrap = useRef<HTMLDivElement>(null);
  const count = countUnread(convs);
  const rows = messageRows(convs);
  const label = count > 0 ? `${t("Messages")}: ${t("{n} new answers", { n: count })}` : t("Messages");

  // Closes on a click outside or on Escape, so the list never stays open over the page.
  useEffect(() => {
    if (!open) return;
    const onDown = (e: MouseEvent) => {
      if (wrap.current && !wrap.current.contains(e.target as Node)) setOpen(false);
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

  const markAll = async () => {
    setBusy(true);
    try {
      // allSettled: one session that cannot be updated must not stop the others from being marked.
      await Promise.allSettled(convs.filter((c) => c.unread && !c.archived).map((c) => setUnread(c.id, false)));
    } finally {
      setBusy(false);
      onChanged?.();
    }
  };

  const badge = count > 0 && (
    <span
      className={
        variant === "header"
          ? "absolute -right-1 -top-1 grid min-w-[1.1rem] place-items-center rounded-full bg-accent px-1 text-[10px] font-semibold leading-4 text-white"
          : "ml-auto rounded-full bg-accent px-1.5 text-[10px] font-semibold leading-4 text-white"
      }
      aria-hidden="true"
    >
      {count > 9 ? "9+" : count}
    </span>
  );

  return (
    <div ref={wrap} className={variant === "header" ? "relative" : "relative w-full"}>
      {variant === "header" ? (
        <button
          type="button"
          onClick={() => setOpen((v) => !v)}
          aria-expanded={open}
          aria-label={label}
          title={label}
          className="relative inline-flex size-9 items-center justify-center rounded-lg text-soft transition-colors hover:bg-card hover:text-ink"
        >
          <Icon name="bell" size={16} />
          {badge}
        </button>
      ) : (
        <button
          type="button"
          onClick={() => setOpen((v) => !v)}
          aria-expanded={open}
          aria-label={label}
          className="flex w-full items-center gap-2.5 rounded-lg px-2 py-1.5 text-left text-sm text-soft hover:bg-card hover:text-ink"
        >
          <Icon name="bell" size={16} /> {t("Messages")}
          {badge}
        </button>
      )}
      {open && (
        <div
          role="dialog"
          aria-label={t("Messages")}
          className={`absolute z-40 mt-1 w-80 max-w-[calc(100vw-2rem)] overflow-hidden rounded-xl border border-line bg-panel shadow-xl ${
            variant === "header" ? "right-0 top-full" : "left-0 top-full"
          }`}
        >
          <div className="flex items-center justify-between border-b border-line px-4 py-2.5">
            <span className="text-sm font-medium">{t("Messages")}</span>
            <span className="text-xs text-soft">{count > 0 ? t("{n} new answers", { n: count }) : t("No new answers")}</span>
          </div>
          {rows.length === 0 ? (
            <p className="px-4 py-6 text-center text-sm text-soft">{t("No messages yet")}</p>
          ) : (
            <ul className="max-h-[60vh] overflow-y-auto py-1">
              {rows.map((c) => (
                <li key={c.id}>
                  <button
                    type="button"
                    onClick={() => {
                      setOpen(false);
                      void onOpen(c.id);
                    }}
                    className="flex w-full items-center gap-2.5 px-4 py-2 text-left text-sm hover:bg-card"
                  >
                    <span
                      className={`size-2 shrink-0 rounded-full ${c.unread ? "bg-accent" : "bg-transparent"}`}
                      aria-label={c.unread ? t("New answer") : undefined}
                    />
                    <span className={`min-w-0 flex-1 truncate ${c.unread ? "font-medium text-ink" : "text-soft"}`}>{c.title}</span>
                    <span className="shrink-0 text-xs text-soft">{relativeTime(c.updated)}</span>
                  </button>
                </li>
              ))}
            </ul>
          )}
          <div className="flex items-center justify-end border-t border-line px-4 py-2">
            <button
              type="button"
              onClick={() => void markAll()}
              disabled={busy || count === 0}
              className="rounded-md px-2.5 py-1 text-sm text-accent hover:bg-accent-soft disabled:opacity-40"
            >
              {t("Mark all as seen")}
            </button>
          </div>
        </div>
      )}
    </div>
  );
}
