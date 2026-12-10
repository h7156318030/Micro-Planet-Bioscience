"use client";

import { useEffect, useRef, useState } from "react";
import { getInstallStatus, installPackages, type InstallJob } from "@/lib/api";
import { alertError, btnSecondary } from "@/components/settings/ui";
import { useI18n } from "@/lib/i18n";

/** Installs the given packages into the Biomni environment, after a confirmation, and shows the pip output until it ends. */
export function PackageInstaller({ packages, onDone }: { packages: string[]; onDone?: () => void }) {
  const { t } = useI18n();
  const [job, setJob] = useState<InstallJob | null>(null);
  const [error, setError] = useState<string | null>(null);
  const timer = useRef<ReturnType<typeof setInterval> | null>(null);

  const stopWatching = () => {
    if (timer.current) clearInterval(timer.current);
    timer.current = null;
  };

  const watch = () => {
    stopWatching();
    timer.current = setInterval(() => {
      getInstallStatus()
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

  // An install started before the page was opened keeps being shown.
  useEffect(() => {
    getInstallStatus()
      .then((s) => {
        setJob(s);
        if (s.running) watch();
      })
      .catch(() => undefined);
    return stopWatching;
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const start = async () => {
    if (!window.confirm(t("Install {list} into the Micro-Planet Bioscience environment now? This downloads them from the package index.", { list: packages.join(", ") }))) return;
    setError(null);
    try {
      setJob(await installPackages(packages));
      watch();
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    }
  };

  const running = job?.running === true;
  return (
    <div className="space-y-2">
      <button type="button" onClick={start} disabled={running || packages.length === 0} className={btnSecondary}>
        {running ? t("Installing…") : t("Install {n} missing", { n: packages.length })}
      </button>
      {error && <div className={alertError}>{error}</div>}
      {job && job.log.length > 0 && (
        <pre className="max-h-40 overflow-auto rounded-md bg-paper-2 p-2 text-xs whitespace-pre-wrap break-words">{job.log.slice(-8).join("\n")}</pre>
      )}
      {job && !job.running && job.returncode !== null && (
        <p className="text-xs text-ink-2">
          {job.returncode === 0 ? t("Installed. Restart Micro-Planet Bioscience to use the new packages.") : t("The install failed. See the output above.")}
        </p>
      )}
    </div>
  );
}
