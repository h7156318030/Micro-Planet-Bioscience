"use client";

export type PanelId = "plan" | "results" | "library" | "browser" | "sources" | "skills" | "compute" | "notes";
/** The switches, one per part of the layout: the to-do strip above the box, and the tabs of the side panel. */
export const PANELS: { id: PanelId; label: string }[] = [
  { id: "plan", label: "To-do" },
  { id: "results", label: "Files" },
  { id: "browser", label: "Browser" },
  { id: "sources", label: "Sources" },
  { id: "skills", label: "Skills and tools" },
];
// Compute, notes and jobs moved out of the side panel: Compute to Settings → Runtime and the conversation's Notes & compute dialog,
// Notes and Jobs to that dialog. Their ids stay in PanelId so saved layouts still load.

const KEY = "panels.v2"; // v2: the side panel starts with Files only (Sources and Skills and tools are off until switched on in the View menu); the Library tab is gone

/** What the side panel shows before the person chooses: Files, and the files opened as tabs. Sources, Skills and tools and the Browser stay out of the way and are one
 *  switch away in the View menu. (`library` is kept in the type only so that old saved layouts still read; nothing uses it.) */
export const DEFAULT_PANELS: Record<PanelId, boolean> = { plan: true, results: true, library: false, browser: false, sources: false, skills: false, compute: true, notes: true };

export function readPanels(): Record<PanelId, boolean> {
  const all: Record<PanelId, boolean> = { ...DEFAULT_PANELS };
  try {
    const v = JSON.parse(localStorage.getItem(KEY) ?? "{}");
    for (const p of PANELS) if (typeof v[p.id] === "boolean") all[p.id] = v[p.id];
  } catch {}
  return all;
}

export function writePanels(v: Record<PanelId, boolean>) {
  try {
    localStorage.setItem(KEY, JSON.stringify(v));
  } catch {}
}
