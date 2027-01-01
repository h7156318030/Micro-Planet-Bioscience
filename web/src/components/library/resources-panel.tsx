"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import { getMounts, getResources, listProjects, putMount, type Mounts, type Project, type ResourceItem, type Resources } from "@/lib/api";
import { useI18n } from "@/lib/i18n";
import { cardBox, inputCls } from "@/components/settings/ui";
import { MountGrid, type MountItem } from "@/components/library/mount-grid";
import { SoftwareList } from "@/components/library/software-list";
import { OptionalCard } from "@/components/settings/optional-card";
import { ToolUniverseCard } from "@/components/conversation/tooluniverse-card";
import { ToolExtensions } from "@/components/library/tool-extensions";
import { BioModelHub } from "@/components/library/bio-model-hub";

type Tab = "tools" | "packages" | "extension" | "biohub";

/** The ready-made specialist functions (Biomni's, and ours) that the agent finds with find_tools and runs with run_tool: listed here so they can be read, searched and checked. */
function FunctionList({ items }: { items: ResourceItem[] }) {
  const { t } = useI18n();
  const [q, setQ] = useState("");
  const [more, setMore] = useState(false);
  const words = q.trim().toLowerCase();
  const shown = items.filter((i) => !words || `${i.name} ${i.description}`.toLowerCase().includes(words));
  const ok = (i: ResourceItem) => !i.status || i.status === "available";
  return (
    <details className={cardBox}>
      <summary className="cursor-pointer text-sm font-medium">
        {t("Specialist functions")} <span className="text-xs font-normal text-soft">{items.length}</span>
        <span className="ml-2 text-xs font-normal text-soft">{t("The agent finds them with find_tools and runs them with run_tool: database queries, genomics, pharmacology, literature, charts.")}</span>
      </summary>
      <div className="mt-3 space-y-2">
        <input value={q} onChange={(e) => setQ(e.target.value)} placeholder={t("Search")} aria-label={t("Search")} className={`${inputCls} !w-64`} />
        <ul className="grid gap-2 sm:grid-cols-2">
          {shown.slice(0, more ? 400 : 40).map((i) => (
            <li key={i.name} className="rounded-lg border border-line p-2">
              <p className="flex items-center gap-2">
                <span className="break-all font-mono text-xs font-medium">{i.name}</span>
                {!ok(i) && <span className="shrink-0 rounded bg-codebg px-1.5 py-0.5 text-[10px] text-warn" title={i.note}>{t(i.status ?? "")}</span>}
              </p>
              <p className="mt-0.5 line-clamp-2 text-xs text-soft">{i.description}</p>
            </li>
          ))}
        </ul>
        {!more && shown.length > 40 && (
          <button type="button" onClick={() => setMore(true)} className="text-xs text-accent hover:underline">
            {t("Show all {n}", { n: shown.length })}
          </button>
        )}
      </div>
    </details>
  );
}

/** The screen of the agent's tools: the tools it works with (mountable groups), the software packages it can use when it writes code, and the extensions (more tools, found on demand). */
export function ResourcesPanel() {
  const { t } = useI18n();
  const [tab, setTab] = useState<Tab>("tools");
  const [projects, setProjects] = useState<Project[]>([]);
  const [projectId, setProjectId] = useState("quick");
  const [mounts, setMounts] = useState<Mounts | null>(null);
  const [resources, setResources] = useState<Resources | null>(null);
  const [query, setQuery] = useState("");
  const [error, setError] = useState<string | null>(null);

  const loadResources = useCallback(() => {
    getResources().then(setResources).catch((e) => setError(e instanceof Error ? e.message : String(e)));
  }, []);
  useEffect(() => {
    listProjects().then(setProjects).catch(() => undefined);
    loadResources();
  }, [loadResources]);
  const load = useCallback(() => {
    getMounts(projectId)
      .then((m) => {
        setMounts(m);
        setError(null);
      })
      .catch((e) => setError(e instanceof Error ? e.message : String(e)));
  }, [projectId]);
  useEffect(() => {
    load();
  }, [load]);

  const tools: MountItem[] = useMemo(
    () =>
      (mounts?.tools ?? []).map((g) => ({ id: g.id, title: t(g.title), text: t(g.description), base: g.base, mounted: g.mounted, category: g.category, locked: g.protected, stats: g.stats })),
    [mounts, t],
  );
  const change = (item: MountItem, patch: { mounted?: boolean; base?: boolean }) =>
    putMount({ kind: "tool", ref: item.id, project_id: projectId, ...patch })
      .then(setMounts)
      .catch((e) => setError(e instanceof Error ? e.message : String(e)));

  const nBase = tools.filter((x) => x.base).length;
  const nExtension = tools.length - nBase;
  const mountsLoaded = mounts !== null;
  const pill = (id: Tab, label: string, n?: number) => (
    <button
      key={id}
      type="button"
      role="tab"
      aria-selected={tab === id}
      onClick={() => setTab(id)}
      className={`rounded-full border px-3 py-1 text-sm ${tab === id ? "border-accent bg-accent-soft text-accent" : "border-line text-soft hover:border-accent"}`}
    >
      {label}
      {n !== undefined && <span className="ml-1 text-xs">{n}</span>}
    </button>
  );
  const tabs = (
    <div role="tablist" aria-label={t("Tools")} className="flex items-center gap-2">
      {pill("tools", t("Tools"), mountsLoaded ? nBase : undefined)}
      {pill("packages", t("Packages"), resources?.libraries.filter((i) => i.installed !== false).length)}
      {pill("extension", t("Extension"), mountsLoaded ? nExtension : undefined)}
      {pill("biohub", t("Bio-Models"), 7)}
    </div>
  );

  return (
    <div className="h-full overflow-y-auto">
      <div className="mx-auto max-w-5xl space-y-4 px-6 py-5">
        {error && <p className="text-sm text-warn">{error}</p>}
        {tab === "tools" && (
          <>
            {!mountsLoaded ? (
              <div className="space-y-4">
                <div className="flex flex-wrap items-center gap-2">{tabs}</div>
                <p className="text-sm text-soft">{t("Loading…")}</p>
              </div>
            ) : (
              <MountGrid kind="tool" only="base" items={tools} projects={projects} projectId={projectId} onProject={setProjectId} onChange={change} lead={tabs} />
            )}
            {resources && resources.tools.length > 0 && <FunctionList items={resources.tools} />}
          </>
        )}
        {tab === "extension" && (
          <>
            {!mountsLoaded ? (
              <div className="space-y-4">
                <div className="flex flex-wrap items-center gap-2">{tabs}</div>
                <p className="text-sm text-soft">{t("Loading…")}</p>
              </div>
            ) : (
              <MountGrid kind="tool" only="optional" items={tools} projects={projects} projectId={projectId} onProject={setProjectId} onChange={change} lead={tabs} empty={t("No extension tools are listed.")} />
            )}
            <ToolUniverseCard />
            <ToolExtensions />
          </>
        )}
        {tab === "packages" && (
          <>
            <div className="flex flex-wrap items-center gap-2">
              {tabs}
              <input value={query} onChange={(e) => setQuery(e.target.value)} placeholder={t("Search")} aria-label={t("Search")} className={`${inputCls} ml-auto !w-56`} />
            </div>
            <OptionalCard />
            {resources && !resources.ready && <p className="text-sm text-soft">{t("The agent is still loading; refresh this page shortly.")}</p>}
            <p className="text-xs text-soft">{t("Python / R / command-line software the agent can use when writing code")}</p>
            {resources?.ready && <SoftwareList libraries={resources.libraries} data={resources.data} query={query} onChanged={loadResources} />}
          </>
        )}
        {tab === "biohub" && (
          <>
            <div className="flex flex-wrap items-center gap-2">{tabs}</div>
            <BioModelHub />
          </>
        )}
      </div>
    </div>
  );
}
