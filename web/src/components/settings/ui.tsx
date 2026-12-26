"use client";

import { useEffect, useRef, useState } from "react";
import { useI18n } from "@/lib/i18n";

// Shared control styles (design tokens, see docs/SETTINGS_DESIGN.md). Every settings control uses one of these.
export const btnPrimary = "rounded-lg bg-accent px-3.5 py-1.5 text-sm font-medium text-on-accent shadow-xs hover:opacity-95 disabled:opacity-40";
export const btnSecondary = "rounded-lg border border-line bg-card px-3.5 py-1.5 text-sm text-ink hover:bg-panel disabled:opacity-50";
export const btnSecondaryHover = "rounded-lg border border-line bg-card px-3.5 py-1.5 text-sm text-ink hover:border-accent/70 hover:bg-panel disabled:opacity-50";
export const btnSmall = "rounded-lg border border-line bg-card px-2.5 py-1 text-xs font-medium text-ink hover:border-accent/70";
export const btnDanger = "rounded-lg border border-warn/60 bg-card px-2.5 py-1 text-xs font-medium text-warn hover:bg-warn/5 disabled:opacity-40";
export const alertError = "rounded-lg border border-warn/30 bg-warn/10 px-3.5 py-2 text-sm text-warn";

export const btnGhost = "rounded-lg border border-line px-3 py-1.5 text-sm hover:border-accent";
export const panel = "rounded-xl border border-line bg-panel/60 p-3.5";
export const panelStack = "space-y-2 rounded-xl border border-line bg-panel/60 p-3.5";
export const panelWarn = "rounded-xl border border-warn/40 bg-warn/5 p-3 text-sm text-warn";
// Shared by the connected-apps store and the other lists of cards (P5-4): one card and one chip style.
export const cardBox = "rounded-2xl border border-line bg-card p-4 shadow-xs";
export const chipBox = "rounded-full border border-line bg-panel px-2.5 py-0.5 text-xs text-soft";
export const chipWarn = "rounded-full border border-warn/60 bg-warn/5 px-2.5 py-0.5 text-xs text-warn";

export const inputCls = "w-full rounded-lg border border-line bg-paper px-3 py-2 text-sm text-ink outline-none focus:border-accent";

/** A card's title. Its explanation, where a card needs one, shows when the pointer rests on the title; nothing else is written out. */
export function Card({ title, hint, children }: { title?: string; hint?: string; children: React.ReactNode }) {
  return (
    <section className="space-y-4 rounded-2xl border border-line bg-card p-5 shadow-xs">
      {title && (
        <h2 title={hint} className="font-serif text-[18px] font-semibold tracking-tight text-ink">
          {title}
        </h2>
      )}
      {children}
    </section>
  );
}

/** A field's label. Its explanation, where it needs one, shows when the pointer rests on the label. */
export function Field({ label, hint, children }: { label: string; hint?: string; children: React.ReactNode }) {
  return (
    <div className="space-y-2">
      <div title={hint} className="text-sm font-medium">
        {label}
      </div>
      {children}
    </div>
  );
}

export function Segmented<T extends string>({
  value,
  options,
  onChange,
  label,
}: {
  value: T;
  options: { id: T; label: string; hint?: string }[];
  onChange: (v: T) => void;
  label: string;
}) {
  return (
    <div role="radiogroup" aria-label={label} className="inline-flex flex-wrap gap-1 rounded-lg bg-codebg p-1">
      {options.map((o) => (
        <button
          key={o.id}
          type="button"
          role="radio"
          aria-checked={value === o.id}
          title={o.hint}
          onClick={() => onChange(o.id)}
          className={`rounded-md px-3.5 py-1.5 text-sm ${value === o.id ? "bg-accent-soft font-medium text-accent shadow-sm" : "text-soft hover:text-ink"}`}
        >
          {value === o.id && <span className="mr-1">✓</span>}
          {o.label}
        </button>
      ))}
    </div>
  );
}

/** The tabs of one page: a plain underlined row (AIPOCH's page tabs), lighter than the filled choice group of `Segmented`. */
export function Tabs<T extends string>({
  value,
  options,
  onChange,
  label,
}: {
  value: T;
  options: { id: T; label: string; hint?: string }[];
  onChange: (v: T) => void;
  label: string;
}) {
  return (
    <div role="tablist" aria-label={label} className="flex flex-wrap gap-x-6 gap-y-1 border-b border-line">
      {options.map((o) => (
        <button
          key={o.id}
          type="button"
          role="tab"
          aria-selected={value === o.id}
          title={o.hint}
          onClick={() => onChange(o.id)}
          className={`-mb-px border-b-2 px-0.5 pb-2 text-sm ${value === o.id ? "border-accent font-medium text-ink" : "border-transparent text-soft hover:text-ink"}`}
        >
          {o.label}
        </button>
      ))}
    </div>
  );
}

export function Toggle({ checked, onChange, label, hint, badge }: { checked: boolean; onChange: (v: boolean) => void; label: string; hint?: string; badge?: string }) {
  return (
    <div className="flex items-center justify-between gap-6 py-1">
      <div title={hint} className="flex min-w-0 items-center gap-2 text-[15px] font-medium">
        {label}
        {badge && <span className="rounded bg-codebg px-1.5 text-xs font-normal text-soft">{badge}</span>}
      </div>
      <button
        type="button"
        role="switch"
        aria-checked={checked}
        aria-label={label}
        onClick={() => onChange(!checked)}
        className={`relative h-5 w-9 shrink-0 rounded-full transition-colors ${checked ? "bg-accent" : "bg-line"}`}
      >
        <span className={`absolute top-0.5 h-4 w-4 rounded-full bg-white transition-all ${checked ? "left-[1.15rem]" : "left-0.5"}`} />
      </button>
    </div>
  );
}

/** A list of short texts the user can add to and remove from (custom instructions). */
export function ListEditor({ items, onChange, placeholder, max, maxChars = 500 }: { items: string[]; onChange: (v: string[]) => void; placeholder: string; max: number; maxChars?: number }) {
  const { t } = useI18n();
  const [draft, setDraft] = useState("");
  const add = () => {
    const text = draft.trim();
    if (!text || items.includes(text) || items.length >= max) return;
    onChange([...items, text.slice(0, maxChars)]);
    setDraft("");
  };
  return (
    <div className="space-y-2">
      {items.length === 0 ? (
        <p className="text-xs text-soft">{t("Nothing yet. Write one below and press Enter to add it.")}</p>
      ) : (
        <ol className="space-y-1.5">
          {items.map((item, i) => (
            <li key={item} className="flex items-start gap-2 rounded-lg border border-line bg-paper px-3 py-2 text-sm">
              <span className="mt-0.5 w-4 shrink-0 text-xs text-soft">{i + 1}.</span>
              <span className="min-w-0 flex-1 whitespace-pre-wrap break-words">{item}</span>
              <button
                type="button"
                onClick={() => onChange(items.filter((x) => x !== item))}
                aria-label={t("Delete item {n}", { n: i + 1 })}
                title={t("Delete")}
                className="shrink-0 text-soft hover:text-warn"
              >
                ✕
              </button>
            </li>
          ))}
        </ol>
      )}
      <div className="flex gap-2">
        <input
          value={draft}
          onChange={(e) => setDraft(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter" && !e.nativeEvent.isComposing) {
              e.preventDefault();
              add();
            }
          }}
          maxLength={maxChars}
          placeholder={items.length >= max ? t("Up to {max} items", { max }) : placeholder}
          disabled={items.length >= max}
          aria-label={placeholder}
          className={inputCls}
        />
        <button
          type="button"
          onClick={add}
          disabled={!draft.trim() || items.length >= max}
          className="shrink-0 rounded-md border border-line px-3 text-sm hover:border-accent disabled:opacity-40"
        >
          {t("Add")}
        </button>
      </div>
    </div>
  );
}

/**
 * A settings page's tab. It opens on the `tab` of the address when that names one of the page's tabs (search results and links use it),
 * and a tab chosen on the page is written to the address, so a reload stays on the same tab.
 */
export function useUrlTab<T extends string>(tabs: readonly T[], first: T): [T, (v: T) => void] {
  const [tab, setTab] = useState<T>(first);
  useEffect(() => {
    const q = new URLSearchParams(window.location.search).get("tab");
    if (q && (tabs as readonly string[]).includes(q)) setTab(q as T);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);
  const choose = (v: T) => {
    setTab(v);
    const url = new URL(window.location.href);
    url.searchParams.set("tab", v);
    window.history.replaceState(null, "", url.toString());
  };
  return [tab, choose];
}

export type SaveState = "idle" | "saving" | "saved" | "error";

/** Calls `save(value)` shortly after `value` stops changing (not for the first value), and reports how it went. */
export function useAutosave<T>(value: T | null, save: (v: T) => Promise<unknown>, delay = 700): { state: SaveState; error: string | null } {
  const [state, setState] = useState<SaveState>("idle");
  const [error, setError] = useState<string | null>(null);
  const first = useRef(true);
  const latest = useRef(save);
  useEffect(() => {
    latest.current = save;
  });
  useEffect(() => {
    if (value === null) {
      first.current = true;
      return;
    }
    if (first.current) {
      first.current = false;
      return;
    }
    const t0 = setTimeout(() => setState("saving"), 0);
    const timer = setTimeout(async () => {
      try {
        await latest.current(value);
        setState("saved");
        setError(null);
      } catch (e) {
        setState("error");
        setError(e instanceof Error ? e.message : String(e));
      }
    }, delay);
    return () => {
      clearTimeout(t0);
      clearTimeout(timer);
    };
  }, [value, delay]);
  return { state, error };
}

export function SaveBadge({ state, error }: { state: SaveState; error: string | null }) {
  const { t } = useI18n();
  return (
    <p className={`text-xs ${state === "error" ? "text-warn" : "text-soft"}`} role="status" aria-live="polite">
      {state === "saving"
        ? t("Saving…")
        : state === "saved"
          ? t("Saved automatically")
          : state === "error"
            ? t("Save failed: {error}", { error: error ?? "" })
            : t("Changes are saved automatically")}
    </p>
  );
}

/** A long explanation behind a "?" button: the page stays short, and the text opens when the researcher asks for it. */
export function Help({ title, children }: { title: string; children: React.ReactNode }) {
  const [open, setOpen] = useState(false);
  return (
    <div className="space-y-2">
      <button
        type="button"
        aria-expanded={open}
        onClick={() => setOpen((v) => !v)}
        className="inline-flex items-center gap-2 text-sm font-medium text-ink hover:text-accent"
      >
        <span aria-hidden="true" className="grid size-5 place-items-center rounded-full border border-line text-[11px] text-soft">?</span>
        {title}
      </button>
      {open && <div className="rounded-lg border border-line bg-paper-2 p-4 text-sm leading-relaxed text-soft">{children}</div>}
    </div>
  );
}
