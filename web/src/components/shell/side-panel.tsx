"use client";

import { useEffect, useState } from "react";
import type { Source } from "@/lib/citations";
import { useI18n } from "@/lib/i18n";
import { Icon } from "@/components/ui/icon";
import { CARD } from "@/components/ui/surface";
import { SaveLinkButton } from "@/components/library/save-to-library";

/** A right-panel block that folds; whether it is open is remembered per block. */
export function SideSection({
  id,
  title,
  count,
  defaultOpen = true,
  children,
}: {
  id: string;
  title: string;
  count?: number;
  defaultOpen?: boolean;
  children: React.ReactNode;
}) {
  const { t } = useI18n();
  const [open, setOpen] = useState(defaultOpen);
  useEffect(() => {
    const timer = setTimeout(() => {
      try {
        const v = localStorage.getItem(`side:${id}`);
        if (v !== null) setOpen(v === "1");
      } catch {}
    }, 0);
    return () => clearTimeout(timer);
  }, [id]);
  const toggle = () =>
    setOpen((o) => {
      try {
        localStorage.setItem(`side:${id}`, o ? "0" : "1");
      } catch {}
      return !o;
    });
  return (
    <section className={`${CARD} px-3.5 py-3`}>
      <button
        type="button"
        onClick={toggle}
        aria-expanded={open}
        className={`flex w-full items-center gap-1.5 text-left text-sm font-semibold hover:text-accent ${open ? "mb-2.5" : ""}`}
      >
        <Icon name="chevron" size={14} className={`text-soft transition-transform ${open ? "" : "-rotate-90"}`} />
        {title}
        {count !== undefined && count > 0 && <span className="font-sans text-xs font-normal text-soft">{t("({count})", { count })}</span>}
      </button>
      {open && children}
    </section>
  );
}

export function ProgressBar({ done, total }: { done: number; total: number }) {
  const { t } = useI18n();
  const pct = total ? Math.round((done / total) * 100) : 0;
  return (
    <div className="mb-2" role="progressbar" aria-valuemin={0} aria-valuemax={total} aria-valuenow={done} aria-label={t("Plan progress")}>
      <div className="h-1.5 overflow-hidden rounded-full bg-codebg">
        <div className="h-full rounded-full bg-accent transition-all" style={{ width: `${pct}%` }} />
      </div>
      <p className="mt-1 text-xs text-soft">{t("Done {done} / {total}", { done, total })}</p>
    </div>
  );
}

const KIND_LABEL: Record<Source["kind"], string> = { paper: "Paper", db: "Database", web: "Web" };

/** The identifier a source is written as in an answer: its address, DOI or PMID. */
function identifierOf(s: Source): string {
  if (s.key.startsWith("url:")) return s.key.slice(4);
  if (s.key.startsWith("doi:")) return s.key.slice(4);
  if (s.key.startsWith("pmid:")) return s.key.slice(5);
  return s.key;
}

/** Rows that name the same work (the same title, ignoring case and spacing) become one group, in their original order. */
function groupBySameWork(items: Source[]): Source[][] {
  const groups: Source[][] = [];
  const byTitle = new Map<string, Source[]>();
  for (const s of items) {
    const key = s.title ? s.title.trim().toLowerCase().replace(/\s+/g, " ").slice(0, 160) : "";
    if (!key) {
      groups.push([s]);
      continue;
    }
    const existing = byTitle.get(key);
    if (existing) existing.push(s);
    else {
      const group = [s];
      byTitle.set(key, group);
      groups.push(group);
    }
  }
  return groups;
}

/** Every source the tools touched in this conversation, with a kind filter. Sources the answer cites come first; the rest
 *  (seen while searching, not cited) are folded below. Raw API endpoints are left out. */
export function SourceList({ ledger, answer = "" }: { ledger: Source[]; answer?: string }) {
  const { t } = useI18n();
  const [kind, setKind] = useState<Source["kind"] | null>(null);
  const rows = ledger.filter((s) => s.reader);
  const kinds = (Object.keys(KIND_LABEL) as Source["kind"][]).filter((k) => rows.some((s) => s.kind === k));
  const isCited = (s: Source) => {
    if (!answer) return false;
    const id = identifierOf(s);
    return (id && answer.includes(id)) || (!!s.href && answer.includes(s.href));
  };
  const cited = rows.filter((s) => isCited(s) && (!kind || s.kind === kind));
  const others = rows.filter((s) => !isCited(s) && (!kind || s.kind === kind));
  if (!rows.length) return <p className="text-sm text-soft">{t("Papers, database entries and web pages the tools find will appear here.")}</p>;
  // U3: the same paper listed under a DOI and a PMID is one row; its other identifiers follow the title.
  const list = (items: Source[]) => (
    <ul className="max-h-72 space-y-1.5 overflow-y-auto text-sm">
      {groupBySameWork(items).map((group) => {
        const [first, ...others] = group;
        return (
          <li key={first.key} className="flex gap-2">
            <span className="mt-0.5 shrink-0 rounded bg-codebg px-1.5 text-xs text-soft">{t(KIND_LABEL[first.kind])}</span>
            <span className="min-w-0">
              <a href={first.href} target="_blank" rel="noreferrer" className="break-words text-accent underline [overflow-wrap:anywhere]">
                {first.title || first.label}
              </a>
              {first.href && <SaveLinkButton url={first.href} title={first.title || ""} />}
              {others.length > 0 && (
                <span className="ml-1 text-xs text-soft">
                  {others.map((o) => (
                    <a key={o.key} href={o.href} target="_blank" rel="noreferrer" className="mr-2 underline hover:text-accent">
                      {o.label}
                    </a>
                  ))}
                </span>
              )}
            </span>
          </li>
        );
      })}
    </ul>
  );
  return (
    <div>
      {kinds.length > 1 && (
        <div className="mb-2 flex flex-wrap gap-1.5">
          {[null, ...kinds].map((k) => (
            <button
              key={k ?? "all"}
              type="button"
              aria-pressed={kind === k}
              onClick={() => setKind(k)}
              className={`rounded-full border px-2 py-0.5 text-xs ${kind === k ? "border-accent bg-accent-soft text-accent" : "border-line text-soft hover:border-accent"}`}
            >
              {k ? t(KIND_LABEL[k]) : t("All")}
            </button>
          ))}
        </div>
      )}
      {cited.length > 0 && (
        <div className="mb-2">
          <p className="mb-1 text-xs text-soft">{t("Cited in the answer ({n})", { n: cited.length })}</p>
          {list(cited)}
        </div>
      )}
      {others.length > 0 && (
        <details className="text-sm">
          <summary className="cursor-pointer select-none text-xs text-soft hover:text-accent">
            {t("Seen while searching, not cited ({n})", { n: others.length })}
          </summary>
          <div className="mt-1">{list(others)}</div>
        </details>
      )}
      {cited.length === 0 && others.length === 0 && <p className="text-sm text-soft">{t("No sources match this filter.")}</p>}
    </div>
  );
}
