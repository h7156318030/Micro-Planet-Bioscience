/** The research short film: made by the backend in the background (biomni_ui/film), apart from the conversation. This is what the page needs to know about a film job and about the
 *  film component (the part of the film maker that is downloaded on request), as pure functions so web/tests can check them. */
export type VideoKind = "explain" | "replay";
/** "adapted": the film maker in this app's own window and name, in English or Chinese; "standard": the open-source film maker unchanged, in its own look, in English. */
export type FilmVariant = "adapted" | "standard";
export type FilmLanguage = "en" | "zh";
/** The Chinese voices (an English film is spoken by the film maker's own voice). */
export type VoiceName = "auto" | "edge" | "doubao" | "windows";
export type FilmState = "running" | "done" | "failed" | "cancelled";

export type FilmJob = {
  id: string;
  conversation_id: string;
  kind: VideoKind;
  variant?: FilmVariant;
  state: FilmState;
  step: number;
  steps: number;
  label: string;
  started: number;
  elapsed: number;
  title: string;
  language: string;
  error: string;
  voice: string;
  seconds: number;
  /** true when the film is a player (player.html); films made by the removed quick maker are MP4 files and have none */
  player?: boolean;
};

/** The Chinese voices to choose from, in the order shown. `ready` comes from the backend (what is installed or has a key). */
export const VOICES: { id: VoiceName; name: string; note: string }[] = [
  { id: "auto", name: "Automatic", note: "The best Chinese voice available: Doubao when its key is saved, else the Edge voice." },
  { id: "edge", name: "Edge neural voice (online)", note: "Natural Mandarin. Needs the network." },
  { id: "doubao", name: "Doubao (online)", note: "Needs the Doubao key saved for the live voice." },
  { id: "windows", name: "Windows voice (offline)", note: "The plainest. Always works." },
];

/** The newest film that is still being made, if any. */
export function activeFilm(films: FilmJob[]): FilmJob | undefined {
  return films.find((f) => f.state === "running");
}

/** The newest finished film the dialog can play (a player; the MP4 films of the removed quick maker are not shown). */
export function latestDone(films: FilmJob[]): FilmJob | undefined {
  return films.find((f) => f.state === "done" && f.player);
}

export function elapsedText(seconds: number): string {
  const s = Math.max(0, Math.round(seconds));
  if (s < 60) return `${s}`;
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;
}

/** Share of the work done, for the bar: the step being worked on counts as half done. */
export function progressShare(job: Pick<FilmJob, "step" | "steps" | "state">): number {
  if (job.state === "done") return 1;
  if (!job.steps) return 0;
  return Math.min(1, Math.max(0, (job.step - 0.5) / job.steps));
}

/** What the person is told changed between two looks at the list: a film that was running and is now done (or failed). */
export function finishedSince(before: FilmJob[], now: FilmJob[]): FilmJob | undefined {
  const was = new Set(before.filter((f) => f.state === "running").map((f) => f.id));
  return now.find((f) => was.has(f.id) && (f.state === "done" || f.state === "failed"));
}

/** The film component: what a film needs besides the app (its libraries and the narration voice), downloaded on request. */
export type FilmComponent = {
  installed: boolean;
  parts: { node: boolean; dependencies: boolean; package: boolean; model: boolean };
  supported: boolean;
  node: string;
  node_needed: string;
  download_bytes: number;
  size: number;
  job: { state: "idle" | "running" | "done" | "failed" | "cancelled"; phase: string; percent: number; message: string; error: string };
};

/** A size in bytes as megabytes for the page ("131 MB"; a size under a megabyte is "< 1 MB"). */
export function megabytes(bytes: number): string {
  if (!Number.isFinite(bytes) || bytes <= 0) return "0 MB";
  const mb = bytes / (1024 * 1024);
  return mb < 1 ? "< 1 MB" : `${Math.round(mb)} MB`;
}

/** What the page offers for the component: make a film (installed), download it (not installed and it can be), wait (being installed), or explain why it cannot be (no Node, an
 *  unsupported computer). */
export type ComponentAction = "ready" | "download" | "installing" | "no-node" | "unsupported";
export function componentAction(c: FilmComponent): ComponentAction {
  if (c.installed) return "ready";
  if (!c.supported) return "unsupported";
  if (c.job.state === "running") return "installing";
  if (!c.parts.node) return "no-node";
  return "download";
}

/** The share of the download done (0..1) for the bar. */
export function installShare(job: FilmComponent["job"]): number {
  if (job.state === "done") return 1;
  return Math.min(1, Math.max(0, (job.percent || 0) / 100));
}
