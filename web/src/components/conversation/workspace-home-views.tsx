"use client";

import type { Dispatch, RefObject, SetStateAction } from "react";
import { SavedPrompts } from "@/components/history/saved-prompts";
import { ProjectPage } from "@/components/home/project-page";
import { ProjectsHome } from "@/components/home/projects-home";
import { Gallery } from "@/components/results/gallery";
import type { ConversationSummary, Mention, Project } from "@/lib/api";
import { useI18n } from "@/lib/i18n";

interface WorkspaceHomeViewsProps {
  turnsLength: number;
  homeMode: "projects" | "project" | "chat";
  sending: string | null;
  projects: Project[];
  convs: ConversationSummary[];
  projectId: string;
  hello: string;
  saved: { items: string[]; remove: (p: string) => void };
  input: RefObject<HTMLTextAreaElement | null>;
  setPrompt: (value: string | ((prev: string) => string)) => void;
  setPicked: Dispatch<SetStateAction<Mention[]>>;
  setRecipesOpen: Dispatch<SetStateAction<boolean>>;
  goToProject: (id: string) => void;
  goHome: () => void;
  openConversation: (id: string) => Promise<void>;
  refreshProjects: () => Promise<void>;
  refreshList: () => Promise<void>;
}

export function WorkspaceHomeViews({
  turnsLength,
  homeMode,
  sending,
  projects,
  convs,
  projectId,
  hello,
  saved,
  input,
  setPrompt,
  setPicked,
  setRecipesOpen,
  goToProject,
  goHome,
  openConversation,
  refreshProjects,
  refreshList,
}: WorkspaceHomeViewsProps) {
  const { t } = useI18n();
  if (turnsLength !== 0) return null;

  return (
    <>
      {homeMode === "projects" && (
        <div className="pt-2">
          <ProjectsHome
            projects={projects.map((p) => ({ id: p.id, name: p.name, count: p.count, updated: p.updated, archived: p.archived }))}
            sessions={convs.map((c) => ({ id: c.id, title: c.title, updated: c.updated, projectId: c.project_id ?? "quick", status: c.status ?? null, archived: Boolean(c.archived) }))}
            onOpenProject={goToProject}
            onOpenSession={openConversation}
            onProjectsChanged={() => {
              void refreshProjects();
              void refreshList();
            }}
            onPickSkill={(skill) => {
              setPicked((p) => (p.some((x) => x.kind === "skill" && x.id === skill.id) ? p : [...p, { kind: "skill", id: skill.id, label: skill.title, hint: skill.description }]));
              input.current?.focus();
              input.current?.scrollIntoView({ block: "center", behavior: "smooth" });
            }}
          />
        </div>
      )}
      {homeMode === "project" && (
        <div className="pt-4">
          <ProjectPage
            projectId={projectId}
            name={projects.find((p) => p.id === projectId)?.name ?? t("Quick task")}
            count={projects.find((p) => p.id === projectId)?.count ?? 0}
            sessions={convs.filter((c) => (c.project_id ?? "quick") === projectId)}
            onBack={goHome}
            onOpenSession={openConversation}
          />
        </div>
      )}
      {homeMode === "chat" && !sending && (
        <div className="pt-12 text-center">
          <svg width="44" height="44" viewBox="0 0 28 28" aria-hidden="true" className="mx-auto mb-5 text-accent">
            <circle cx="14" cy="14" r="12.5" fill="none" stroke="currentColor" strokeWidth="1.5" />
            <path d="M14 5.5c-4.2 2.6-5.6 7.4-3 11.2 1.6 2.3 4.6 3.4 7.2 2.2M14 5.5c3.4 1.6 5 5.2 3.8 8.4" fill="none" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" />
            <circle cx="14" cy="14" r="1.9" fill="currentColor" />
          </svg>
          <h2 className="font-serif text-3xl font-semibold tracking-tight">{t("{greeting}, what would you like to research today?", { greeting: t(hello) })}</h2>
          <p className="mx-auto mt-2 max-w-md text-sm text-soft">{t("The agent first lists a plan, then queries databases and runs code step by step, and finally gives an answer with sources.")}</p>
          <div className="mt-4 flex flex-wrap justify-center gap-2">
            <button
              type="button"
              onClick={() => setRecipesOpen(true)}
              className="rounded-lg border border-line bg-card px-3 py-1.5 text-xs text-ink hover:border-accent"
            >
              ✦ {t("Deterministic Scientific Recipes")} (/recipe)
            </button>
            <button
              type="button"
              onClick={() => {
                setPrompt("/debate ");
                input.current?.focus();
              }}
              className="rounded-lg border border-line bg-card px-3 py-1.5 text-xs text-ink hover:border-accent"
            >
              ⚖ {t("Adversarial red-team hypothesis debate & scorecard")} (/debate)
            </button>
          </div>

          <SavedPrompts
            items={saved.items}
            onPick={(q) => {
              setPrompt(q);
              input.current?.focus();
            }}
            onRemove={saved.remove}
          />
          <Gallery onPick={(q) => { setPrompt(q); input.current?.focus(); }} />
        </div>
      )}
    </>
  );
}
