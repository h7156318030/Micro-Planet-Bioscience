// Slurm jobs as the Jobs panel shows them: the options a person types, the checks the page makes before sending them (the server checks
// again), and the state of a job. Pure functions, tested in web/tests/slurm-jobs.test.mts.

import type { Job, SlurmOptions } from "./api.ts";

export const DEFAULT_OPTIONS = { name: "biomni", partition: "", time: "", cpus: "1", mem: "", gpus: "0" };
export type SlurmForm = typeof DEFAULT_OPTIONS;

const NAME = /^[A-Za-z0-9_.-]{1,40}$/;
const PARTITION = /^[A-Za-z0-9_.,-]{1,60}$/;
const TIME = /^(?:\d{1,3}-)?\d{1,2}(?::\d{2}){0,2}$/;
const MEM = /^\d{1,6}[KMGT]?$/;

export type FormProblem = { key: string; vars?: Record<string, string | number> };

/** What is wrong with the options, as English source strings (the page translates them). An empty list means they can be sent. */
export function formProblems(f: SlurmForm): FormProblem[] {
  const out: FormProblem[] = [];
  if (!NAME.test(f.name.trim())) out.push({ key: "The job name may use letters, digits, dot, dash and underscore (1 to 40)." });
  if (f.partition.trim() && !PARTITION.test(f.partition.trim())) out.push({ key: "The partition name is not valid." });
  if (f.time.trim() && !TIME.test(f.time.trim())) out.push({ key: "The time limit is written as minutes, HH:MM:SS or D-HH:MM:SS." });
  const cpus = Number(f.cpus);
  if (!Number.isInteger(cpus) || cpus < 1 || cpus > 512) out.push({ key: "CPUs must be between 1 and 512." });
  if (f.mem.trim() && !MEM.test(f.mem.trim())) out.push({ key: "Memory is a number with an optional K, M, G or T (for example 16G)." });
  const gpus = Number(f.gpus);
  if (!Number.isInteger(gpus) || gpus < 0 || gpus > 16) out.push({ key: "GPUs must be between 0 and 16." });
  return out;
}

/** The options as the server takes them: numbers as numbers, empty text left out. */
export function toOptions(f: SlurmForm): SlurmOptions {
  const o: SlurmOptions = { name: f.name.trim(), cpus: Number(f.cpus), gpus: Number(f.gpus) };
  if (f.partition.trim()) o.partition = f.partition.trim();
  if (f.time.trim()) o.time = f.time.trim();
  if (f.mem.trim()) o.mem = f.mem.trim();
  return o;
}

/** A job handed to a scheduler (not a command running on this computer). */
export function isSlurm(job: Pick<Job, "kind">): boolean {
  return job.kind === "slurm";
}

/** Whether the job can still change: queued or running. A finished, failed or cancelled job is left alone. */
export function isActive(job: Pick<Job, "status">): boolean {
  return job.status === "queued" || job.status === "running";
}

/** The cluster jobs that need asking about: Slurm jobs that are still active. */
export function toRefresh(jobs: Job[]): string[] {
  return jobs.filter((j) => isSlurm(j) && isActive(j)).map((j) => j.id);
}

/** The scheduler's own word for the state, shown beside ours only when it says more (for example PENDING while we say "Queued"). */
export function schedulerState(job: Pick<Job, "kind" | "slurm_state" | "status">): string {
  if (!isSlurm(job) || !job.slurm_state) return "";
  return job.slurm_state;
}

/** The folder the results were brought back to, as the page says it, or "" when none were. */
export function resultsLine(job: Pick<Job, "results">): { key: string; vars: Record<string, string | number> } | null {
  const r = job.results;
  if (!r) return null;
  const folder = r.folder.replace(/\\/g, "/").split("/").pop() ?? r.folder;
  return { key: "{n} files were brought back into {folder} in this task's folder.", vars: { n: r.files.length, folder } };
}
