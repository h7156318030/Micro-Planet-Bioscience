"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { getMounts, type Mounts } from "@/lib/api";
import { useI18n } from "@/lib/i18n";
import { cardBox } from "@/components/settings/ui";

/** The ways to give the agent more tools, in one place: each is a card with what is there now and where to add more. Nothing is installed from here. */
export function ToolExtensions() {
  const { t } = useI18n();
  const [m, setM] = useState<Mounts | null>(null);
  useEffect(() => {
    let alive = true;
    getMounts("quick")
      .then((r) => alive && setM(r))
      .catch(() => undefined);
    return () => {
      alive = false;
    };
  }, []);
  const cards: { title: string; text: string; count: string; href: string; action: string }[] = [
    {
      title: t("MCP servers"),
      text: t("Connect any MCP server by its address (and key): the tools it offers join the agent's tools at once."),
      count: m ? `${m.mcp.filter((x) => x.enabled).length}/${m.mcp.length}` : "…",
      href: "/apps",
      action: t("Connect an app or MCP server"),
    },
    {
      title: t("Database connectors"),
      text: t("Connectors that ship with the app (PubMed, ClinicalTrials, UniProt and others): switch each on or off, and check that it works."),
      count: m ? `${m.connectors.filter((x) => x.enabled).length}/${m.connectors.length}` : "…",
      href: "/mounts?tab=connectors",
      action: t("Manage connectors"),
    },
    {
      title: t("Skills"),
      text: t("A skill is a written procedure that can call any tool and run scripts. Write one, import one from the web, or save a finished task as a skill."),
      count: m ? `${m.skills.length}` : "…",
      href: "/mounts?tab=skills",
      action: t("Write or import a skill"),
    },
    {
      title: t("Local apps"),
      text: t("Programs on this computer that the agent may start once a project mounts them."),
      count: m ? `${m.apps.length}` : "…",
      href: "/mounts?tab=apps",
      action: t("Find, add and run local apps"),
    },
  ];
  return (
    <section className="mt-6">
      <h2 className="font-serif text-base font-semibold">{t("Tool extensions")}</h2>
      <p className="mt-1 text-sm text-soft">{t("Ways to give the agent more tools. The agent can also install and import any Python or R package in its own session; those are listed under Packages.")}</p>
      <ul className="mt-3 grid gap-3 sm:grid-cols-2">
        {cards.map((c) => (
          <li key={c.title} className={`${cardBox} flex flex-col gap-1`}>
            <p className="flex items-baseline justify-between gap-2 font-medium">
              {c.title}
              <span className="text-xs font-normal text-soft">{c.count}</span>
            </p>
            <p className="text-xs text-soft">{c.text}</p>
            <Link href={c.href} className="mt-auto pt-2 text-sm text-accent hover:underline">
              {c.action} →
            </Link>
          </li>
        ))}
      </ul>
    </section>
  );
}
