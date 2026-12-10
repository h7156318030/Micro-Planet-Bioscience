"use client";

import { ProjectList } from "@/components/home/project-list";
import { SessionList } from "@/components/home/session-list";
import { SkillStarter } from "@/components/home/skill-starter";
import type { Skill } from "@/lib/api";
import type { HomeProject, HomeSession } from "@/lib/home-lists";
import { useI18n } from "@/lib/i18n";
import { relativeTime } from "@/lib/time";

export type { HomeProject, HomeSession } from "@/lib/home-lists";

/**
 * The workspace's home: sessions that are running come first as cards, then the projects and the sessions side by side (each searchable and filtered), then
 * the skills to start from. Opening a project shows its sessions; opening a session shows the conversation.
 */
export function ProjectsHome({
  projects,
  sessions,
  onOpenProject,
  onOpenSession,
  onPickSkill,
  onProjectsChanged,
}: {
  projects: HomeProject[];
  sessions: HomeSession[];
  onOpenProject: (id: string) => void;
  onOpenSession: (id: string) => void;
  onPickSkill: (skill: Skill) => void;
  onProjectsChanged: () => void;
}) {
  const { t } = useI18n();
  const projectName = (id: string) => (id === "quick" ? t("Quick task") : (projects.find((p) => p.id === id)?.name ?? ""));
  const running = sessions
    .filter((s) => s.status === "running" && !s.archived)
    .sort((a, b) => b.updated - a.updated)
    .slice(0, 6);

  return (
    <div className="mx-auto w-full max-w-[1080px] space-y-8 text-left">
      {running.length > 0 && (
        <section aria-label={t("Running sessions")} className="grid gap-3 md:grid-cols-2 lg:grid-cols-3">
          {running.map((s) => (
            <button
              key={s.id}
              type="button"
              onClick={() => onOpenSession(s.id)}
              className="flex min-h-[140px] flex-col rounded-2xl border border-line bg-card p-4 text-left shadow-sm hover:border-accent"
            >
              <span className="flex items-center justify-between gap-3">
                <span className="rounded-md bg-accent-soft px-2 py-0.5 text-xs font-medium text-accent">{t("Running")}</span>
                <span className="shrink-0 text-xs text-soft">{relativeTime(s.updated)}</span>
              </span>
              <span className="mt-3 line-clamp-2 text-[15px] font-semibold">{s.title}</span>
              <span className="mt-auto truncate pt-3 text-xs text-soft">{projectName(s.projectId)}</span>
            </button>
          ))}
        </section>
      )}

      <div className="grid items-start gap-6 lg:grid-cols-2">
        <ProjectList projects={projects} onOpen={onOpenProject} onChanged={onProjectsChanged} />
        <SessionList sessions={sessions} projects={projects} onOpen={onOpenSession} />
      </div>

      <SkillStarter onPick={onPickSkill} />
    </div>
  );
}
