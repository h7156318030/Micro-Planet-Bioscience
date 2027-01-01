"use client";

import Link from "next/link";
import { useI18n } from "@/lib/i18n";

/** The pages of the resource center, all in one column. The first five are what a project works with (each is a tab of the mounts screen: choose what is mounted
 *  on the project); the managing pages (write or import a skill, connect an app) are opened from there. Capabilities and tools are listed, not mounted. */
export type ResourcePage = "skills" | "connectors" | "datasets" | "mcp" | "apps" | "capabilities" | "tools";

const PAGES: { id: ResourcePage; label: string; href: string; hint: string }[] = [
  { id: "skills", label: "Skills", href: "/mounts?tab=skills", hint: "Written procedures the agent follows for a kind of task" },
  { id: "connectors", label: "Databases", href: "/mounts?tab=connectors", hint: "Online databases the agent queries live (UniProt, ClinVar, ChEMBL, ClinicalTrials…): nothing is downloaded" },
  { id: "datasets", label: "Datasets", href: "/mounts?tab=datasets", hint: "Data files kept on this computer (the data lake) that the agent analyses with code; each is downloaded the first time it is used" },
  { id: "mcp", label: "Connections (MCP)", href: "/mounts?tab=mcp", hint: "Outside services connected to the agent over the MCP protocol: databases, documents, notes, patents… Add them from the app store here. A database that is also built in (Databases) is used from the built-in one first" },
  { id: "apps", label: "Programs on this computer", href: "/mounts?tab=apps", hint: "Programs installed on this computer (Word, a music player…) that the agent may start and operate. Not a connection to a service" },
  { id: "capabilities", label: "Capabilities", href: "/skills?cat=capabilities", hint: "What the agent can do beyond its tools" },
  { id: "tools", label: "Tools and packages", href: "/skills?cat=tools", hint: "The agent's own tools, the software packages it can use in code, and extensions" },
];

const row = (on: boolean) => `flex w-full items-center rounded-lg px-3 py-2 text-left text-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent ${on ? "bg-card font-medium text-ink shadow-sm" : "text-soft hover:bg-card hover:text-ink"}`;

/** The left column of the resource center. With `onSelect` the capability and tool rows switch the page in place; the others are links. */
export function ResourceNav({ current, onSelect }: { current: ResourcePage | null; onSelect?: (id: "capabilities" | "tools") => void }) {
  const { t } = useI18n();
  return (
    <aside className="hidden w-56 shrink-0 flex-col overflow-y-auto border-r border-line bg-panel px-3 py-5 md:flex">
      <div className="px-3">
        <h1 className="font-serif text-lg font-semibold">{t("Resource center")}</h1>
      </div>
      <nav aria-label={t("Category")} className="mt-5 space-y-0.5">
        {PAGES.map((p) =>
          onSelect && (p.id === "capabilities" || p.id === "tools") ? (
            <button key={p.id} type="button" title={t(p.hint)} aria-current={current === p.id ? "page" : undefined} onClick={() => onSelect(p.id as "capabilities" | "tools")} className={row(current === p.id)}>
              {t(p.label)}
            </button>
          ) : (
            <Link key={p.id} href={p.href} title={t(p.hint)} aria-current={current === p.id ? "page" : undefined} className={row(current === p.id)}>
              {t(p.label)}
            </Link>
          ),
        )}
      </nav>
    </aside>
  );
}
