/**
 * Which files a task made are its result and which are working material. A task writes many files on the way (search results, downloaded source documents, rendered previews,
 * screenshots, scripts, earlier versions); only a few are what the person asked for. When the answer names files, those are the results (and the plan); when it names none,
 * the documents, slides, sheets, pictures and videos outside working folders are. Everything else is working material: still there, but not in front.
 */
export type ArtifactRole = "final" | "intermediate";

/** Folders a run keeps its working files in. A file here is working material even when the answer names it. */
const WORKING_FOLDER = /(^|[\\/])(work|execution_trace|checkpoints?|\.ipynb_checkpoints|__pycache__|node_modules|\.cache|cache|tmp|temp|scratch|pubmed_search_ids|jobs|intermediate|intermediates|raw|assets|sources|renders?|previews?|downloads)[\\/]/i;
/** Files people hand on: documents, slides, sheets, tables, pictures, video, audio, a rendered page. */
const DELIVERABLE = /\.(docx?|pptx?|xlsx?|csv|tsv|pdf|html?|png|jpe?g|gif|svg|webp|mp4|webm|mov|mp3|wav|zip|7z)$/i;
/** A text file that is a report, whatever it is named in the answer. */
const REPORT_NAME = /(report|summary|brief|readme|报告|总结|摘要|综述|简报)/i;
const MARKDOWN = /\.(md|markdown)$/i;
/** The plan a complex task writes first (plan.md in its folder): the person reads it, so it is in front, not working material. */
const PLAN_DOCUMENT = /^plan\.md$/i;

/** A full path that is in no task's own folder: a library document or a program file the steps only mentioned. Such a file is a source, not a result. */
const outsideTasks = (path: string) => /^(?:[a-z]:[\\/]|\/)/i.test(path) && /[\\/]biomni[^\\/]*[\\/]/i.test(path) && !/[\\/]results[\\/]/i.test(path);

export function artifactRole(a: { name?: string; path: string }, mentioned: boolean, anyNamed = false): ArtifactRole {
  const path = a.path || a.name || "";
  const name = a.name || path.split(/[\\/]/).pop() || "";
  if (WORKING_FOLDER.test(path) || outsideTasks(path)) return "intermediate";
  if (PLAN_DOCUMENT.test(name)) return "intermediate"; // plan.md is a working/planning artifact, not a user deliverable
  if (mentioned) return "final";
  if (anyNamed) return "intermediate"; // the answer says which files are the result: the others were made on the way
  if (DELIVERABLE.test(name)) return "final";
  if (MARKDOWN.test(name) && REPORT_NAME.test(name)) return "final";
  return "intermediate";
}

/** Whether an answer names at least one of these files as a result (the plan does not count: it is always in front). */
export function namesAny(answer: string, files: { name: string; path: string }[]): boolean {
  return files.some((f) => !PLAN_DOCUMENT.test(f.name) && !WORKING_FOLDER.test(f.path) && !outsideTasks(f.path) && mentionedIn(answer, f.name));
}

/** Whether the answer names the file: its whole name, delimited (`a.png` is not in `data.png`, `report.pdf` is not in `report.pdf.bak`). Same rule as agent/auto_deliver.py. */
export function mentionedIn(answer: string, name: string): boolean {
  if (!name || !answer) return false;
  const escaped = name.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
  return new RegExp(`(?:^|[^\\w.\\-])${escaped}(?![\\w\\-])(?!\\.\\w)`, "i").test(answer);
}

export const ROLE_ORDER: ArtifactRole[] = ["final", "intermediate"];
