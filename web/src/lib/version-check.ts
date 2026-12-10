// The check of a result file's version history against the disk, as the Versions tab shows it. Pure functions, tested in
// web/tests/version-check.test.mts.

import type { VersionCheck } from "./api.ts";

/** A path with forward slashes, so a Windows path and the relative one the server keeps can be compared. */
export function normPath(p: string): string {
  return p.replace(/\\/g, "/");
}

/** The check row of one file. The page may know the file by its full path, the server keeps it relative to the conversation's folder. */
export function rowFor(rows: VersionCheck[], path: string): VersionCheck | null {
  const p = normPath(path);
  return rows.find((r) => p === r.path || p.endsWith(`/${r.path}`)) ?? null;
}

export type StatusView = { tone: "ok" | "warn" | "soft"; text: string; canKeep: boolean };

/** What to say about a file's check status (English source strings, translated on the page). `canKeep`: the change can be kept as a new version. */
export function statusView(status: VersionCheck["status"]): StatusView {
  switch (status) {
    case "same":
      return { tone: "ok", text: "The file on disk is the latest version (checked just now).", canKeep: false };
    case "changed":
      return { tone: "warn", text: "The file on disk differs from its latest version: it was changed outside the app.", canKeep: true };
    case "missing":
      return { tone: "soft", text: "The file is not in the folder any more. Its versions are kept; Restore brings one back.", canKeep: false };
    case "blob_missing":
      return { tone: "warn", text: "The stored copy of the latest version is missing, so it cannot be restored.", canKeep: false };
    case "blob_corrupt":
      return { tone: "warn", text: "The stored copy of the latest version is damaged and cannot be trusted.", canKeep: false };
  }
}

/** The result of bringing older files into the version history: how many files, in how many folders, and how many folders failed. */
export function adoptSummary(r: { adopted: Record<string, string[]>; files: number }): { files: number; folders: number; errors: number } {
  const entries = Object.values(r.adopted);
  const errors = entries.filter((v) => v.length > 0 && String(v[0]).startsWith("error:")).length;
  return { files: r.files, folders: entries.length - errors, errors };
}
