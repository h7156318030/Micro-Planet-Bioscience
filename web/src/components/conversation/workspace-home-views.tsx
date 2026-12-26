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
        <div className="mx-auto max-w-2xl pt-12 text-center">
          <div className="mx-auto mb-5 inline-flex size-12 items-center justify-center rounded-2xl border border-accent/20 bg-accent-soft/70 text-accent shadow-xs">
            <svg width="26" height="26" viewBox="0 0 28 28" aria-hidden="true">
              <circle cx="14" cy="14" r="12.5" fill="none" stroke="currentColor" strokeWidth="1.6" />
              <path d="M14 5.5c-4.2 2.6-5.6 7.4-3 11.2 1.6 2.3 4.6 3.4 7.2 2.2M14 5.5c3.4 1.6 5 5.2 3.8 8.4" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" />
              <circle cx="14" cy="14" r="2" fill="currentColor" />
            </svg>
          </div>
          <h2 className="font-serif text-[28px] font-semibold tracking-tight text-ink sm:text-[32px]">{t("{greeting}, what would you like to research today?", { greeting: t(hello) })}</h2>
          <p className="mx-auto mt-2.5 max-w-lg text-[14.5px] leading-relaxed text-soft">{t("The agent first lists a plan, then queries databases and runs code step by step, and finally gives an answer with sources.")}</p>
          <div className="mt-5 flex flex-wrap justify-center gap-2.5">
            <button
              type="button"
              onClick={() => setRecipesOpen(true)}
              className="rounded-full border border-line bg-card px-4 py-2 text-xs font-medium text-ink shadow-xs hover:border-accent/60 hover:bg-accent-soft/40 hover:text-accent"
            >
              ✦ {t("Deterministic Scientific Recipes")} (/recipe)
            </button>
            <button
              type="button"
              onClick={() => {
                setPrompt("/debate ");
                input.current?.focus();
              }}
              className="rounded-full border border-line bg-card px-4 py-2 text-xs font-medium text-ink shadow-xs hover:border-accent/60 hover:bg-accent-soft/40 hover:text-accent"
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
