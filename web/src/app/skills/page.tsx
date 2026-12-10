"use client";

import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { ConnectorsPanel } from "@/components/library/connectors-panel";
import { ResourceNav } from "@/components/library/resource-nav";
import { ResourcesPanel } from "@/components/library/resources-panel";
import { useI18n } from "@/lib/i18n";

/** The two pages of the resource center that are lists, not mounts: what the agent can do beyond its tools (Capabilities), and its tools, software packages and extensions (Tools and packages).
 *  Skills, databases, datasets, connections and programs are one page each, on the mounts screen, where they are also managed; the old addresses of those go there. */
type Cat = "capabilities" | "tools";
const MOVED: Record<string, string> = { skills: "/mounts?tab=skills", database: "/mounts?tab=connectors", knowledge: "/knowledge" };

export default function SkillsPage() {
  const router = useRouter();
  const { t } = useI18n();
  const [cat, setCat] = useState<Cat>("tools");
  useEffect(() => {
    const timer = setTimeout(() => {
      try {
        const want = new URLSearchParams(window.location.search).get("cat") ?? "";
        if (MOVED[want]) router.replace(MOVED[want]);
        else if (want === "capabilities" || want === "tools") setCat(want);
        else router.replace("/mounts?tab=skills"); // the bare address used to open the skills
      } catch {}
    }, 0);
    return () => clearTimeout(timer);
  }, [router]);

  return (
    <div className="flex h-full min-h-0">
      <ResourceNav current={cat} onSelect={(id) => setCat(id)} />
      <div className="min-w-0 flex-1 overflow-y-auto">
        <div className="mx-auto max-w-5xl px-6 py-8">
          <p className="mb-5 text-sm text-soft">{t("What a project works with is chosen under Skills, Databases, Datasets, MCP servers and Local apps. Here the items themselves are listed.")}</p>
          {cat === "tools" ? <ResourcesPanel /> : <ConnectorsPanel kind="capabilities" />}
        </div>
      </div>
    </div>
  );
}
