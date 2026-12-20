"use client";

import { useEffect, useRef, useState } from "react";
import { getRInstallStatus, startRInstall, type RInstallStatus } from "@/lib/api/r-install";
import { alertError, btnSecondary } from "@/components/settings/ui";
import { useI18n } from "@/lib/i18n";

const CRAN_URL = "https://cran.r-project.org/";

export function RInstaller({ onDone }: { onDone?: () => void }) {
  const { t } = useI18n();
  const [confirming, setConfirming] = useState(false);
  const [job, setJob] = useState<RInstallStatus | null>(null);
  const [error, setError] = useState<string | null>(null);
  const timer = useRef<ReturnType<typeof setInterval> | null>(null);

  const stopWatching = () => {
    if (timer.current) clearInterval(timer.current);
    timer.current = null;
  };

  const watch = () => {
    stopWatching();
    timer.current = setInterval(() => {
      getRInstallStatus()
        .then((s) => {
          setJob(s);
          if (!s.running) {
            stopWatching();
            onDone?.();
          }
        })
        .catch((e) => {
          stopWatching();
          setError(e instanceof Error ? e.message : String(e));
        });
    }, 1500);
  };

  useEffect(() => {
    getRInstallStatus()
      .then((s) => {
        if (s.id !== null || s.running || s.log.length > 0) setJob(s);
        if (s.running) watch();
      })
      .catch(() => undefined);
    return stopWatching;
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const runInstall = async () => {
    setConfirming(false);
    setError(null);
    try {
      const s = await startRInstall();
      setJob(s);
      if (s.running) watch();
      else if (s.returncode === 0) onDone?.();
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    }
  };

  const running = job?.running === true;
  const failed = job !== null && !job.running && job.returncode !== null && job.returncode !== 0;
  const fallbackUrl = job?.fallback_url || CRAN_URL;

  return (
    <div className="space-y-2">
      {!confirming ? (
        <button
          type="button"
          onClick={() => setConfirming(true)}
          disabled={running}
          className={btnSecondary}
        >
          {running ? t("Installing R…") : t("Install R")}
        </button>
      ) : (
        <div className="flex flex-wrap items-center gap-2 rounded-md border border-line bg-paper-2 px-3 py-2 text-xs">
          <span className="text-ink">{t("Install R via winget/brew?")}</span>
          <button type="button" onClick={runInstall} className={btnSecondary}>
            {t("Confirm install")}
          </button>
          <button
            type="button"
            onClick={() => setConfirming(false)}
            className="rounded-md border border-line px-2.5 py-1 text-xs text-ink-2 hover:bg-paper"
          >
            {t("Cancel")}
          </button>
        </div>
      )}
      {error && <div className={alertError}>{error}</div>}
      {job && job.log.length > 0 && (
        <pre className="max-h-40 overflow-auto rounded-md bg-paper-2 p-2 text-xs whitespace-pre-wrap break-words">
          {job.log.slice(-10).join("\n")}
        </pre>
      )}
      {job && !job.running && job.returncode === 0 && (
        <p className="text-xs text-ink-2">{t("R installed cleanly. Environment checks refreshed.")}</p>
      )}
      {(failed || error) && (
        <p className="text-xs text-warn">
          {t("Automatic R installation failed or is unavailable.")}{" "}
          <a href={fallbackUrl} target="_blank" rel="noopener noreferrer" className="underline hover:text-ink">
            {t("Download R from CRAN")}
          </a>
        </p>
      )}
    </div>
  );
}
