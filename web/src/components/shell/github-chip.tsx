"use client";

import { useEffect, useState } from "react";
import { getGithub, updateCheck, updateStatus } from "@/lib/api";
import { useI18n } from "@/lib/i18n";

const CHECKED_KEY = "update.checkedAt";
const DAY_MS = 24 * 60 * 60 * 1000;

/** The project's public GitHub repository in the top bar: a link with its star count, and a dot when an update is out. The page checks for an update itself, once a day (nothing is
 *  downloaded or changed by the check; applying one is Settings → Updates, after a confirmation). The repository is the update source (core/updater.py). */
export function GithubChip({ onOpenUpdates }: { onOpenUpdates?: () => void }) {
  const { t } = useI18n();
  const [info, setInfo] = useState<{ url: string; stars: number | null; repo: string } | null>(null);
  const [update, setUpdate] = useState<string | null>(null); // the newer version, when there is one

  useEffect(() => {
    let alive = true;
    getGithub()
      .then((g) => alive && setInfo(g))
      .catch(() => undefined);
    let last = 0;
    try {
      last = Number(localStorage.getItem(CHECKED_KEY) ?? 0);
    } catch {}
    if (Date.now() - last > DAY_MS) {
      // Asked once a day whatever the answer is (no release yet, or offline, is an answer): a page that cannot be answered must not ask again at every load.
      try {
        localStorage.setItem(CHECKED_KEY, String(Date.now()));
      } catch {}
      updateCheck()
        .then((r) => {
          if (alive && r.available) setUpdate(r.latest);
        })
        .catch(() => undefined);
    } else {
      // checked within a day: what the last check found
      updateStatus()
        .then((s) => alive && s.last_check?.available && setUpdate(s.last_check.latest))
        .catch(() => undefined);
    }
    return () => {
      alive = false;
    };
  }, []);

  if (!info) return null;
  const stars = info.stars === null ? "" : info.stars >= 1000 ? `${(info.stars / 1000).toFixed(1)}k` : String(info.stars);
  return (
    <span className="mr-1 inline-flex items-center gap-1">
      <a
        href={info.url}
        target="_blank"
        rel="noopener noreferrer"
        title={t("{repo} on GitHub. Star it there to follow the project.", { repo: info.repo })}
        aria-label={t("Open the project on GitHub")}
        className="inline-flex h-8 items-center gap-1.5 rounded-lg border border-line px-2 text-xs text-soft hover:bg-card hover:text-ink"
      >
        <svg width="14" height="14" viewBox="0 0 16 16" fill="currentColor" aria-hidden="true">
          <path d="M8 0C3.58 0 0 3.58 0 8a8 8 0 0 0 5.47 7.59c.4.07.55-.17.55-.38v-1.33c-2.23.48-2.7-1.07-2.7-1.07-.36-.93-.89-1.17-.89-1.17-.73-.5.05-.49.05-.49.8.06 1.23.83 1.23.83.72 1.23 1.88.87 2.34.67.07-.52.28-.87.5-1.07-1.78-.2-3.64-.89-3.64-3.95 0-.87.31-1.59.82-2.15-.08-.2-.36-1.02.08-2.12 0 0 .67-.21 2.2.82a7.6 7.6 0 0 1 4 0c1.53-1.04 2.2-.82 2.2-.82.44 1.1.16 1.92.08 2.12.51.56.82 1.28.82 2.15 0 3.07-1.87 3.75-3.65 3.95.29.25.54.73.54 1.48v2.2c0 .21.15.46.55.38A8 8 0 0 0 16 8c0-4.42-3.58-8-8-8Z" />
        </svg>
        <span className="hidden sm:inline">GitHub</span>
        <span aria-hidden="true">☆</span>
        {stars && <span>{stars}</span>}
      </a>
      {update && (
        <button
          type="button"
          onClick={onOpenUpdates}
          title={t("A newer version is out: {version}. Open Settings → Updates.", { version: update })}
          aria-label={t("A newer version is out: {version}. Open Settings → Updates.", { version: update })}
          className="inline-flex h-8 items-center gap-1 rounded-lg px-2 text-xs text-accent hover:bg-card"
        >
          <span aria-hidden="true" className="size-2 rounded-full bg-accent" />
          <span className="hidden sm:inline">{t("Update")}</span>
        </button>
      )}
    </span>
  );
}
