/** Where a scheduled task's runs are kept, as the Schedules page asks for it and says it. */

import type { Schedule, ScheduleInput, ScheduleProjectMode } from "./api";

type Placed = { project_mode?: ScheduleProjectMode | null; project_id?: string | null };

/** The project fields of a save: only a chosen project names one; the server keeps a job's own project itself. */
export function projectChoice(form: Placed): Pick<ScheduleInput, "project_mode" | "project_id"> {
  const mode = form.project_mode ?? "own";
  return { project_mode: mode, project_id: mode === "existing" ? (form.project_id ?? null) : null };
}

/** The words after the project's name on a schedule's card. */
export function resultsPlace(job: Pick<Schedule, "project_mode" | "project_name">, t: (text: string) => string): string {
  if (job.project_mode === "shared") return job.project_name ? t("(shared with other tasks)") : t("The shared Scheduled project");
  if (job.project_mode === "existing") return job.project_name ? "" : t("The chosen project is gone; the next run makes one of its own");
  return job.project_name ? t("(its own)") : t("A project of its own, made at the next run");
}

/** Whether "Move to its own project" has something to do: the job has run, and either shares a project or has no project of its own yet. */
export function canMoveRuns(job: Pick<Schedule, "project_mode" | "own_project" | "history" | "last_conversation_id">): boolean {
  const ran = Boolean(job.last_conversation_id) || (job.history ?? []).some((r) => r.conversation_id);
  return ran && (job.project_mode === "shared" || (job.project_mode === "own" && !job.own_project));
}
