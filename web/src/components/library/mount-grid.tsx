"use client";

import { useMemo, useState, type ReactNode } from "react";
import type { Project, MountDetail, MountKind } from "@/lib/api";
import { useI18n } from "@/lib/i18n";
import { cardBox, inputCls } from "@/components/settings/ui";
import { StatsLine, type ItemStats } from "@/components/library/stats-line";
import { ResourceDetail, promptFor, startTaskWith } from "@/components/library/resource-detail";
import { useRouter } from "next/navigation";

export { StatsLine };

/** One resource of a kind (a skill, a database connector, a dataset, a tool group, …) as the mount screens show it. */
export type MountItem = {
  id: string;
  title: string;
  text: string;
  base: boolean;
  mounted: boolean;
  off?: boolean;
  tag?: string;
  category?: string;
  /** a tool group the agent cannot work without: it cannot be taken off */
  locked?: boolean;
  stats?: ItemStats | null;
};
export type { ItemStats } from "@/components/library/stats-line";

export function Switch({ on, label, onClick, disabled }: { on: boolean; label: string; onClick: () => void; disabled?: boolean }) {
  return (
    <button
      type="button"
      role="switch"
      aria-checked={on}
      aria-label={label}
      disabled={disabled}
      onClick={onClick}
      className={`relative h-5 w-9 shrink-0 rounded-full border transition-colors disabled:opacity-50 ${on ? "border-accent bg-accent" : "border-line bg-paper"}`}
    >
      <span className={`absolute top-0.5 h-3.5 w-3.5 rounded-full bg-white shadow transition-all ${on ? "left-[18px]" : "left-0.5 bg-soft"}`} />
    </button>
  );
}

type Filter = "base" | "optional";

/**
 * The cards of one kind of resource with the toolbar above them: the base and the extension (optional) resources side by side as two pills, a search box, a category choice and the
 * project the switches are for. A base resource is on every project; an extension is on only where it is mounted (or when the agent asks for it, see the mounts rules).
 * `lead` goes first in the toolbar (the tools screen puts its own tabs there), `only` fixes the filter and hides the two pills.
 */
export function MountGrid({
  items,
  projects,
  projectId,
  onProject,
  onChange,
  lead,
  trailing,
  only,
  empty,
  kind,
  detailActions,
}: {
  items: MountItem[];
  projects: Project[];
  projectId: string;
  onProject: (id: string) => void;
  onChange: (item: MountItem, patch: { mounted?: boolean; base?: boolean }) => void;
  lead?: ReactNode;
  trailing?: ReactNode;
  only?: Filter;
  empty?: string;
  /** with the kind, every card gets Details (a panel with what is in it) and Use (a new task that starts with it) */
  kind?: MountKind;
  /** what only some resources have in their panel (a skill of the person's own can be edited) */
  detailActions?: (d: MountDetail, close: () => void) => ReactNode;
}) {
  const { t } = useI18n();
  const router = useRouter();
  const [open, setOpen] = useState<string | null>(null);
  const [chosen, setFilter] = useState<Filter>("base");
  const [query, setQuery] = useState("");
  const [category, setCategory] = useState("");
  const nBase = items.filter((i) => i.base).length;
  const nOptional = items.length - nBase;
  // the pill that has nothing in it is not the one to open on
  const filter: Filter = only ?? (chosen === "base" && nBase === 0 && nOptional > 0 ? "optional" : chosen);
  const categories = useMemo(() => [...new Set(items.map((i) => i.category).filter((c): c is string => Boolean(c)))].sort(), [items]);
  const q = query.trim().toLowerCase();
  const shown = items.filter(
    (i) => (filter === "base" ? i.base : !i.base) && (!category || i.category === category) && (!q || `${i.title} ${i.text} ${i.id}`.toLowerCase().includes(q)),
  );
  const pill = (id: Filter, label: string, n: number) => (
    <button
      key={id}
      type="button"
      aria-pressed={filter === id}
      onClick={() => setFilter(id)}
      className={`rounded-full border px-3 py-1 text-sm ${filter === id ? "border-accent bg-accent-soft text-accent" : "border-line text-soft hover:border-accent"}`}
    >
      {label} <span className="text-xs">{n}</span>
    </button>
  );

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-2">
        {lead}
        {!only && (
          <>
            {pill("base", t("Base"), nBase)}
            {pill("optional", t("Extension"), nOptional)}
          </>
        )}
        <input value={query} onChange={(e) => setQuery(e.target.value)} placeholder={t("Search")} aria-label={t("Search")} className={`${inputCls} ml-auto !w-56`} />
        {categories.length > 1 && (
          <select value={category} onChange={(e) => setCategory(e.target.value)} aria-label={t("Category")} className={`${inputCls} !w-40`}>
            <option value="">{t("All categories")}</option>
            {categories.map((c) => (
              <option key={c} value={c}>
                {t(c)}
              </option>
            ))}
          </select>
        )}
        {projects.length > 1 && (
          <select value={projectId} onChange={(e) => onProject(e.target.value)} aria-label={t("Project")} title={t("The project these switches are for")} className={`${inputCls} !w-36`}>
            {projects.map((p) => (
              <option key={p.id} value={p.id}>
                {p.default ? t(p.name) : p.name}
              </option>
            ))}
          </select>
        )}
        {trailing}
      </div>

      {shown.length === 0 ? (
        <p className="text-sm text-soft">{empty ?? t("Nothing here.")}</p>
      ) : (
        <ul className="grid grid-cols-1 gap-3 sm:grid-cols-2 xl:grid-cols-3">
          {shown.map((i) => (
            <li key={i.id} className={`${cardBox} flex min-w-0 flex-col gap-2 ${i.mounted ? "" : "opacity-70"}`}>
              <div className="flex items-start justify-between gap-2">
                <div className="min-w-0">
                  <p className="truncate font-medium">{i.title}</p>
                  <p className="flex flex-wrap gap-1.5 text-[11px] text-soft">
                    {i.tag && <span className="rounded bg-codebg px-1.5 py-px">{t(i.tag)}</span>}
                    {i.category && <span className="rounded bg-codebg px-1.5 py-px">{t(i.category)}</span>}
                    {i.off && <span className="rounded bg-codebg px-1.5 py-px text-warn">{t("Switched off in its own settings")}</span>}
                  </p>
                </div>
                <Switch on={i.mounted} disabled={i.locked} label={t("{name}: mounted on this project", { name: i.title })} onClick={() => onChange(i, { mounted: !i.mounted })} />
              </div>
              {i.text && <p className="line-clamp-2 text-xs text-soft">{i.text}</p>}
              <p className="text-[11px] text-soft">
                <StatsLine stats={i.stats} />
              </p>
              {kind && (
                <div className="mt-auto flex items-center gap-2 pt-1">
                  <button type="button" onClick={() => setOpen(i.id)} className="rounded-md border border-line px-2.5 py-1 text-xs hover:border-accent">
                    {t("Details")}
                  </button>
                  <button
                    type="button"
                    onClick={() => void startTaskWith(kind, i.id, promptFor(kind, i.title, t), projectId, i.mounted, router.push)}
                    title={t("Opens a new task that starts with a request to use it")}
                    className="rounded-md border border-accent px-2.5 py-1 text-xs text-accent hover:bg-accent-soft"
                  >
                    {t("Use")}
                  </button>
                </div>
              )}
              {!i.locked && (
                <label className={`${kind ? "" : "mt-auto "}flex items-center gap-2 text-xs text-soft`}>
                  <input type="checkbox" checked={i.base} onChange={() => onChange(i, { base: !i.base })} aria-label={t("{name}: base resource", { name: i.title })} />
                  {t("Base: mounted on every project by default")}
                </label>
              )}
            </li>
          ))}
        </ul>
      )}
      {kind && open && <ResourceDetail kind={kind} id={open} projectId={projectId} onClose={() => setOpen(null)} actions={detailActions} />}
    </div>
  );
}
