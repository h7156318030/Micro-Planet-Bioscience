"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { Icon } from "@/components/ui/icon";
import { listSkills, skillCallCounts, type Skill } from "@/lib/api";
import { shownSkills, topCategories } from "@/lib/home-lists";
import { useI18n } from "@/lib/i18n";
import { skillDescription, skillSearchText, skillTitle } from "@/lib/messages/skills-zh";

const SHOWN = 8;
const chip = (on: boolean) => `rounded-full border px-3 py-1 text-xs ${on ? "border-accent bg-accent-soft text-accent" : "border-line text-soft hover:border-accent hover:text-ink"}`;

/** "Start from a skill": picking one attaches it to the question about to be written (as @-mentioning it does). The skills used most come first. */
export function SkillStarter({ onPick }: { onPick: (skill: Skill) => void }) {
  const { lang, t } = useI18n();
  const [skills, setSkills] = useState<Skill[] | null>(null);
  const [used, setUsed] = useState<Record<string, number>>({});
  const [query, setQuery] = useState("");
  const [category, setCategory] = useState("all");
  const [error, setError] = useState("");

  useEffect(() => {
    let alive = true;
    listSkills()
      .then((s) => alive && setSkills(s))
      .catch((e) => alive && setError(e instanceof Error ? e.message : String(e)));
    skillCallCounts()
      .then((r) => alive && setUsed(Object.fromEntries(r.items.map((i) => [i.name, i.count]))))
      .catch(() => {}); // without the counts the order is the user's own skills first
    return () => {
      alive = false;
    };
  }, []);

  const shown = shownSkills(skills ?? [], { query, category, used, searchText: (s) => `${skillSearchText(s.id, s.title, s.description, s.category)} ${t(s.category)}` });
  const categories = topCategories(skills ?? []);

  return (
    <section aria-label={t("Start from a skill")}>
      <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
        <h2 className="flex items-center gap-2 text-[17px] font-medium">
          <Icon name="skills" size={16} />
          {t("Start from a skill")}
        </h2>
        <span className="flex items-center gap-3">
          <input
            type="search"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder={t("Search skills")}
            aria-label={t("Search skills")}
            className="w-52 rounded-lg border border-line bg-paper px-2.5 py-1.5 text-sm outline-none focus:border-accent"
          />
          <Link href="/skills" className="text-xs text-accent hover:underline">
            {t("All skills")}
          </Link>
        </span>
      </div>
      <div className="mb-3 flex flex-wrap gap-1.5" role="group" aria-label={t("Skill category")}>
        {["all", "mine", ...categories].map((c) => (
          <button key={c} type="button" aria-pressed={category === c} onClick={() => setCategory(c)} className={chip(category === c)}>
            {c === "all" ? t("All") : c === "mine" ? t("Mine") : t(c)}
          </button>
        ))}
      </div>
      {error ? (
        <p className="text-sm text-warn">{error}</p>
      ) : skills === null ? (
        <p className="text-sm text-soft">{t("Loading…")}</p>
      ) : shown.length === 0 ? (
        <p className="rounded-2xl border border-dashed border-line p-6 text-center text-sm text-soft">{t("No skill matches.")}</p>
      ) : (
        <ul className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
          {shown.slice(0, SHOWN).map((s) => {
            const title = skillTitle(s.id, s.title, lang);
            const desc = skillDescription(s.id, s.description, lang);
            return (
            <li key={s.id}>
              <button type="button" onClick={() => onPick(s)} title={desc} className="flex h-full min-h-[120px] w-full flex-col rounded-2xl border border-line bg-card p-4 text-left shadow-sm hover:border-accent">
                <span className="block text-sm font-semibold">{title}</span>
                <span className="mt-1.5 line-clamp-2 block text-xs text-soft">{desc}</span>
                <span className="mt-auto truncate pt-2 text-[11px] text-soft">
                  {s.source === "mine" ? t("Mine") : t(s.category)}
                  {used[s.id] ? ` · ${t("used {n} times", { n: used[s.id] })}` : ""}
                </span>
              </button>
            </li>
            );
          })}
        </ul>
      )}
      {shown.length > SHOWN && <p className="mt-2 text-xs text-soft">{t("{n} more: search, or open All skills.", { n: shown.length - SHOWN })}</p>}
    </section>
  );
}
