"use client";

import { Suspense, useCallback, useEffect, useMemo, useState } from "react";
import { usePathname, useSearchParams } from "next/navigation";
import { ResourceNav } from "@/components/library/resource-nav";
import { deleteSkill, getMounts, getSkill, listProjects, organiseMounts, putMount, toggleSkill, type MountDetail, type MountKind, type Mounts, type Project, type SkillInput } from "@/lib/api";
import { alertError } from "@/components/settings/ui";
import { MountGrid, type MountItem } from "@/components/library/mount-grid";
import { McpStore } from "@/components/library/mcp-store";
import { ConnectorsPanel } from "@/components/library/connectors-panel";
import { LocalAppsPanel } from "@/components/library/local-apps-panel";
import { EMPTY_SKILL, SkillEditor, SkillImportPanel } from "@/components/library/skill-manager";
import { useI18n, type Lang } from "@/lib/i18n";
import { skillDescription, skillTitle } from "@/lib/messages/skills-zh";

type TabKey = "skills" | "connectors" | "datasets" | "mcp" | "apps";

/** `views`: the other things a tab has besides its list of what is mounted (the pages that used to be separate are folded in here, so each kind has one page). */
const TABS: { key: TabKey; kind: MountKind; label: string; views: { id: string; label: string }[] }[] = [
  { key: "skills", kind: "skill", label: "Skills", views: [] },
  { key: "connectors", kind: "connector", label: "Databases", views: [{ id: "main", label: "Databases" }, { id: "settings", label: "Settings and keys" }] },
  { key: "datasets", kind: "dataset", label: "Datasets", views: [] },
  { key: "mcp", kind: "mcp", label: "Connections (MCP)", views: [{ id: "main", label: "Connected" }, { id: "store", label: "Add a connection" }] },
  { key: "apps", kind: "app", label: "Programs on this computer", views: [{ id: "main", label: "Programs" }, { id: "find", label: "Find and add" }] },
];

function itemsOf(m: Mounts, tab: TabKey, t: (k: string, v?: Record<string, string | number>) => string, lang: Lang): MountItem[] {
  if (tab === "skills") return m.skills.map((s) => ({ id: s.id, title: skillTitle(s.id, s.title, lang), text: skillDescription(s.id, s.description, lang), base: s.base, mounted: s.mounted, off: !s.enabled, tag: s.source === "builtin" ? "Built-in" : "Mine", category: s.category, stats: s.stats }));
  if (tab === "datasets") return m.datasets.map((d) => ({ id: d.id, title: d.title, text: d.description, base: d.base, mounted: d.mounted, category: d.category, stats: d.stats, tag: d.missing ? "Not downloaded (Settings → General → Packages)" : "Downloaded" }));
  if (tab === "connectors") return m.connectors.map((c) => ({ id: c.id, title: c.title, text: c.mcp_twin ? `${t("{n} tools", { n: c.tools })} · ${t("Also connected as {name} (MCP)", { name: c.mcp_twin })}` : t("{n} tools", { n: c.tools }), base: c.base, mounted: c.mounted, off: !c.enabled, category: c.category, stats: c.stats }));
  if (tab === "mcp") return m.mcp.map((s) => ({ id: s.id, title: s.name, text: s.note, base: s.base, mounted: s.mounted, off: !s.enabled, stats: s.stats }));
  return m.apps.map((a) => ({ id: a.id, title: a.name, text: a.uses ? `${a.uses}×` : "", base: a.base, mounted: a.mounted, category: a.category, stats: a.stats }));
}

/** The resources a project works with, one kind at a time (the kind is chosen in the resource center's column). Each is a base resource (on every project, which a project can still take
 *  off) or an extension (on only where it is mounted). The agent's own lookups follow what is mounted on the project of its task. */
function Mounts() {
  const { lang, t } = useI18n();
  const pathname = usePathname();
  const searchKey = useSearchParams().toString();
  const [projects, setProjects] = useState<Project[]>([]);
  const [projectId, setProjectId] = useState("quick");
  const [data, setData] = useState<Mounts | null>(null);
  const [tab, setTab] = useState<TabKey>("skills");
  const [error, setError] = useState<string | null>(null);
  const [view, setView] = useState("main"); // a tab's own views (see TABS): what is mounted first, then what only that tab has
  const [editor, setEditor] = useState<{ initial: SkillInput; isNew: boolean } | null>(null); // writing or editing a skill
  const [importOpen, setImportOpen] = useState(false);
  useEffect(() => {
    const read = () => {
      const want = new URLSearchParams(window.location.search).get("tab");
      setTab(TABS.some((x) => x.key === want) ? (want as TabKey) : "skills");
      setView("main");
      setEditor(null);
    };
    read();
    window.addEventListener("popstate", read);
    return () => window.removeEventListener("popstate", read);
  }, [pathname, searchKey]);

  const load = useCallback(() => {
    getMounts(projectId)
      .then((m) => {
        setData(m);
        setError(null);
      })
      .catch((e) => setError(e instanceof Error ? e.message : String(e)));
  }, [projectId]);

  useEffect(() => {
    listProjects().then(setProjects).catch(() => undefined);
  }, []);
  useEffect(() => {
    load();
  }, [load]);

  const spec = TABS.find((x) => x.key === tab) ?? TABS[0];
  const items = useMemo(() => (data ? itemsOf(data, tab, t, lang) : []), [data, tab, t, lang]);
  const change = (item: MountItem, patch: { mounted?: boolean; base?: boolean }) =>
    putMount({ kind: spec.kind, ref: item.id, project_id: projectId, ...patch })
      .then(setData)
      .catch((e) => setError(e instanceof Error ? e.message : String(e)));

  const organise = async () => {
    if (!window.confirm(t("Sort by use? What has been used stays a base resource; everything else becomes an extension, which the agent still reaches on demand. You can change each one back."))) return;
    try {
      setData(await organiseMounts(spec.kind, projectId));
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    }
  };

  /** What only a skill has in its panel: switch it off or on, copy a built-in one to edit, and edit or delete one of the person's own. */
  const skillActions = (d: MountDetail, close: () => void) => {
    const row = data?.skills.find((x) => x.id === d.id);
    const fail = (e: unknown) => setError(e instanceof Error ? e.message : String(e));
    const edit = async (copy: boolean) => {
      try {
        const sk = await getSkill(d.id);
        close();
        setEditor({ initial: copy ? { ...sk, id: `${sk.id}-copy`.slice(0, 48) } : { ...sk }, isNew: copy });
      } catch (e) {
        fail(e);
      }
    };
    const btn = "rounded-lg border border-line px-3 py-2 text-sm hover:border-accent";
    return (
      <>
        <button
          type="button"
          className={btn}
          onClick={() =>
            toggleSkill(d.id, row?.enabled === false)
              .then(() => {
                close();
                load();
              })
              .catch(fail)
          }
        >
          {row?.enabled === false ? t("Switch on") : t("Switch off")}
        </button>
        {d.editable ? (
          <>
            <button type="button" className={btn} onClick={() => void edit(false)}>
              {t("Edit")}
            </button>
            <button
              type="button"
              className="rounded-lg border border-warn/60 px-3 py-2 text-sm text-warn"
              onClick={() => {
                if (!window.confirm(t("Delete skill “{title}”?", { title: d.title }))) return;
                deleteSkill(d.id)
                  .then(() => {
                    close();
                    load();
                  })
                  .catch(fail);
              }}
            >
              {t("Delete")}
            </button>
          </>
        ) : (
          <button type="button" className={btn} title={t("Copy this skill to get a version you can edit.")} onClick={() => void edit(true)}>
            {t("Copy as my skill")}
          </button>
        )}
      </>
    );
  };

  return (
    <div className="flex h-full min-h-0">
      <ResourceNav current={tab} />
      <div className="min-w-0 flex-1 overflow-y-auto">
        <div className="mx-auto max-w-5xl space-y-4 px-6 py-5">
          {error && <div className={alertError}>{error}</div>}
          {spec.views.length > 0 && !editor && (
            <div role="tablist" aria-label={t(spec.label)} className="flex gap-2">
              {spec.views.map(({ id, label }) => (
                <button
                  key={id}
                  type="button"
                  role="tab"
                  aria-selected={view === id}
                  onClick={() => {
                    setView(id);
                    if (id === "main") load(); // what was changed in the other view shows here
                  }}
                  className={`rounded-full border px-3 py-1 text-sm ${view === id ? "border-accent bg-accent-soft text-accent" : "border-line text-soft hover:border-accent"}`}
                >
                  {t(label)}
                </button>
              ))}
            </div>
          )}
          {tab === "skills" && importOpen && !editor && <SkillImportPanel onChanged={load} />}
          {editor ? (
            <div className="space-y-3">
              <button type="button" onClick={() => setEditor(null)} className="text-sm text-soft hover:text-ink">
                {t("← Back to skill centre")}
              </button>
              <SkillEditor
                initial={editor.initial}
                isNew={editor.isNew}
                onCancel={() => setEditor(null)}
                onSaved={() => {
                  setEditor(null);
                  load();
                }}
              />
            </div>
          ) : tab === "mcp" && view === "store" ? (
            <McpStore />
          ) : tab === "connectors" && view === "settings" ? (
            <ConnectorsPanel kind="database" />
          ) : tab === "apps" && view === "find" ? (
            <LocalAppsPanel projectId={projectId} />
          ) : !data ? (
            <p className="text-sm text-soft">{t("Loading…")}</p>
          ) : (
            <MountGrid
              key={tab}
              items={items}
              projects={projects}
              projectId={projectId}
              onProject={setProjectId}
              onChange={change}
              kind={spec.kind}
              detailActions={tab === "skills" ? skillActions : undefined}
              trailing={[
                ...(["skills", "datasets", "connectors"].includes(tab)
                  ? [
                      <button key="organise" type="button" onClick={organise} title={t("Base for what was used, extension for the rest")} className="shrink-0 rounded-md border border-line px-2.5 py-1.5 text-sm text-soft hover:border-accent hover:text-ink">
                        {t("Sort by use")}
                      </button>,
                    ]
                  : []),
                ...(tab === "skills"
                  ? [
                      <button key="import" type="button" aria-expanded={importOpen} onClick={() => setImportOpen((v) => !v)} className="shrink-0 rounded-md border border-line px-2.5 py-1.5 text-sm hover:border-accent">
                        {t("Import or update")}
                      </button>,
                      <button key="new" type="button" onClick={() => setEditor({ initial: { ...EMPTY_SKILL }, isNew: true })} className="shrink-0 rounded-md bg-accent px-2.5 py-1.5 text-sm text-white dark:text-black">
                        ＋ {t("New skill")}
                      </button>,
                    ]
                  : []),
              ]}
            />
          )}
        </div>
      </div>
    </div>
  );
}

export default function MountsPage() {
  return (
    <Suspense fallback={null}>
      <Mounts />
    </Suspense>
  );
}
