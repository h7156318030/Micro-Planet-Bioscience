"use client";

import { useEffect, useRef, useState, type KeyboardEvent, type ReactNode } from "react";
import { stepItem, visibleMenus, type Menu, type MenuItem } from "@/lib/menus";
import { useI18n } from "@/lib/i18n";

/**
 * A slim bar above the workspace, as in AIPOCH Open-Science (文件 / 编辑 / 查看 / 帮助): the actions that used to crowd the session
 * header live in menus here. Click a menu to open it; with one open, moving over another switches to it. Arrow keys move,
 * Enter runs, Escape closes. `right` holds the always-needed icons (search, messages, settings).
 */
export function MenuBar({ menus, right }: { menus: Menu[]; right?: ReactNode }) {
  const { t } = useI18n();
  const shown = visibleMenus(menus);
  const [open, setOpen] = useState<string | null>(null);
  const [active, setActive] = useState(-1);
  const wrap = useRef<HTMLDivElement>(null);

  // Closes on a click outside, so a menu never stays open over the page.
  useEffect(() => {
    if (!open) return;
    const onDown = (e: MouseEvent) => {
      if (wrap.current && !wrap.current.contains(e.target as Node)) setOpen(null);
    };
    document.addEventListener("mousedown", onDown);
    return () => document.removeEventListener("mousedown", onDown);
  }, [open]);

  const current = shown.find((m) => m.id === open) ?? null;

  const openMenu = (id: string) => {
    setOpen(id);
    setActive(-1);
  };

  const choose = (item: MenuItem) => {
    if (item.disabled) return;
    setOpen(null);
    item.run?.();
  };

  const onKey = (e: KeyboardEvent<HTMLDivElement>) => {
    if (!current) return;
    if (e.key === "Escape") {
      e.preventDefault();
      setOpen(null);
    } else if (e.key === "ArrowDown" || e.key === "ArrowUp") {
      e.preventDefault();
      setActive(stepItem(current.items, active, e.key === "ArrowDown" ? 1 : -1));
    } else if (e.key === "ArrowRight" || e.key === "ArrowLeft") {
      e.preventDefault();
      const i = shown.findIndex((m) => m.id === current.id);
      const next = shown[(i + (e.key === "ArrowRight" ? 1 : -1) + shown.length) % shown.length];
      openMenu(next.id);
    } else if (e.key === "Enter") {
      const entry = current.items[active];
      if (entry && entry !== "sep") {
        e.preventDefault();
        if (entry.href) window.location.assign(entry.href);
        else choose(entry);
      }
    }
  };

  const rowCls = (on: boolean, disabled?: boolean) =>
    `flex w-full items-center gap-3 px-3 py-1.5 text-left text-sm ${disabled ? "cursor-default text-soft opacity-50" : on ? "bg-accent-soft text-accent" : "hover:bg-card"}`;

  return (
    <div className="flex h-9 shrink-0 items-center gap-1 border-b border-line bg-panel px-2 text-sm" role="menubar" aria-label={t("Menu bar")}>
      <span className="mr-2 hidden select-none px-1 font-serif text-sm font-semibold sm:inline">Micro-Planet Bioscience</span>
      <div ref={wrap} className="relative flex items-center" onKeyDown={onKey}>
        {shown.map((m) => (
          <div key={m.id} className="relative">
            <button
              type="button"
              role="menuitem"
              aria-haspopup="menu"
              aria-expanded={open === m.id}
              onClick={() => (open === m.id ? setOpen(null) : openMenu(m.id))}
              onMouseEnter={() => open && open !== m.id && openMenu(m.id)}
              className={`whitespace-nowrap rounded-md px-2 py-1 sm:px-2.5 ${open === m.id ? "bg-card text-ink" : "text-soft hover:bg-card hover:text-ink"}`}
            >
              {t(m.label)}
            </button>
            {open === m.id && (
              <div role="menu" aria-label={t(m.label)} className="absolute left-0 top-full z-40 mt-1 min-w-[15rem] overflow-hidden rounded-lg border border-line bg-panel py-1 shadow-xl">
                {m.items.map((e, i) =>
                  e === "sep" ? (
                    <div key={`sep-${i}`} role="separator" className="my-1 border-t border-line" />
                  ) : e.href && !e.disabled ? (
                    <a key={e.id} role="menuitem" href={e.href} onClick={() => setOpen(null)} onMouseMove={() => setActive(i)} className={rowCls(active === i)}>
                      <span className="w-4 shrink-0 text-center text-xs">{e.checked ? "✓" : ""}</span>
                      <span className="min-w-0 flex-1 truncate">{e.text ?? t(e.label)}</span>
                      {e.hint && <span className="shrink-0 text-xs text-soft">{e.hint}</span>}
                    </a>
                  ) : (
                    <button
                      key={e.id}
                      type="button"
                      role="menuitem"
                      disabled={e.disabled}
                      onClick={() => choose(e)}
                      onMouseMove={() => !e.disabled && setActive(i)}
                      className={rowCls(active === i, e.disabled)}
                    >
                      <span className="w-4 shrink-0 text-center text-xs">{e.checked ? "✓" : ""}</span>
                      <span className="min-w-0 flex-1 truncate">{e.text ?? t(e.label)}</span>
                      {e.hint && <span className="shrink-0 text-xs text-soft">{e.hint}</span>}
                    </button>
                  ),
                )}
              </div>
            )}
          </div>
        ))}
      </div>
      <div className="ml-auto flex items-center gap-1">{right}</div>
    </div>
  );
}
