"use client";

import { Fragment, useMemo, useRef, useState, type KeyboardEvent } from "react";
import { useI18n } from "@/lib/i18n";
import { filterPalette } from "@/components/shell/palette-filter";

/** One thing the palette can do: a command, a project to switch to, a task to open, a page to go to. */
export type PaletteItem = { id: string; label: string; hint?: string; keywords?: string; /** Shown as a heading above the first item of its group. */ group?: string; run: () => void };

/**
 * U7 (docs/UI_PLAN_2026-11-13.md): Ctrl+K. New task, switch project, search and open tasks, review, go to a page.
 * Arrow keys move, Enter runs, Escape closes. The items are built by the page, so this stays a plain list.
 */
export function CommandPalette({ items, onClose }: { items: PaletteItem[]; onClose: () => void }) {
  const { t } = useI18n();
  const [query, setQuery] = useState("");
  const [index, setIndex] = useState(0);
  const box = useRef<HTMLInputElement>(null);
  const shown = useMemo(() => filterPalette(items, query), [items, query]);
  const active = shown.length ? Math.min(index, shown.length - 1) : 0;

  const run = (item: PaletteItem) => {
    onClose();
    item.run();
  };

  const onKey = (e: KeyboardEvent<HTMLInputElement>) => {
    if (e.key === "ArrowDown") {
      e.preventDefault();
      setIndex(Math.min(active + 1, shown.length - 1));
    } else if (e.key === "ArrowUp") {
      e.preventDefault();
      setIndex(Math.max(active - 1, 0));
    } else if (e.key === "Enter") {
      e.preventDefault();
      if (shown[active]) run(shown[active]);
    } else if (e.key === "Escape") {
      e.preventDefault();
      onClose();
    }
  };

  return (
    <div className="fixed inset-0 z-50 flex items-start justify-center bg-black/30 p-4 pt-[12vh]" onClick={onClose} role="presentation">
      <div
        role="dialog"
        aria-modal="true"
        aria-label={t("Command palette")}
        className="w-full max-w-lg overflow-hidden rounded-xl border border-line bg-panel shadow-xl"
        onClick={(e) => e.stopPropagation()}
      >
        <input
          ref={box}
          autoFocus
          role="combobox"
          aria-expanded="true"
          aria-controls="command-palette-list"
          aria-activedescendant={shown[active] ? `command-palette-${active}` : undefined}
          value={query}
          onChange={(e) => {
            setQuery(e.target.value);
            setIndex(0);
          }}
          onKeyDown={onKey}
          placeholder={t("Type a command, a project or a task…")}
          className="w-full border-b border-line bg-transparent px-4 py-3 text-sm outline-none placeholder:text-soft"
        />
        <ul id="command-palette-list" role="listbox" aria-label={t("Command palette")} className="max-h-[50vh] overflow-y-auto py-1">
          {shown.length === 0 && <li className="px-4 py-3 text-sm text-soft">{t("No matches")}</li>}
          {shown.map((item, i) => (
            <Fragment key={item.id}>
              {item.group && item.group !== shown[i - 1]?.group && (
                <li role="presentation" className="px-4 pb-1 pt-2 text-micro tracking-wider text-soft">
                  {item.group}
                </li>
              )}
              <li
                id={`command-palette-${i}`}
                role="option"
                aria-selected={i === active}
                onMouseMove={() => i !== active && setIndex(i)}
                onClick={() => run(item)}
                className={`flex cursor-pointer items-center gap-3 px-4 py-2 text-sm ${i === active ? "bg-accent-soft text-accent" : ""}`}
              >
                <span className="min-w-0 flex-1 truncate">{item.label}</span>
                {item.hint && <span className="shrink-0 truncate text-xs text-soft">{item.hint}</span>}
              </li>
            </Fragment>
          ))}
        </ul>
        <p className="border-t border-line px-4 py-1.5 text-xs text-soft">{t("↑ ↓ to choose · Enter to run · Esc to close")}</p>
      </div>
    </div>
  );
}
