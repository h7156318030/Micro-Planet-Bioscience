"use client";

import { useEffect, useState } from "react";
import { getAutoUpdate, updateInstallAndRestart, type AutoUpdateState } from "@/lib/api";
import { useI18n } from "@/lib/i18n";

/** Non-intrusive global update bar shown whenever a new release has been silently downloaded & SHA-256 verified in the background. */
export function UpdateBanner() {
  const { t } = useI18n();
  const [st, setSt] = useState<AutoUpdateState | null>(null);
  const [dismissed, setDismissed] = useState(false);
  const [installing, setInstalling] = useState(false);
  const [err, setErr] = useState("");

  useEffect(() => {
    let alive = true;
    const poll = () => {
      getAutoUpdate()
        .then((s) => {
          if (alive) setSt(s);
        })
        .catch(() => {});
    };
    const t0 = setTimeout(poll, 2500);
    const interval = setInterval(poll, 30000);
    return () => {
      alive = false;
      clearTimeout(t0);
      clearInterval(interval);
    };
  }, []);

  if (dismissed || !st || st.phase !== "ready_to_install" || !st.latest) return null;

  const onInstall = async () => {
    if (!window.confirm(t("Install Micro-Planet Bioscience v{version} and restart now? All conversations, memory, knowledge libraries, and installed packs are preserved.", { version: st.latest }))) {
      return;
    }
    setInstalling(true);
    setErr("");
    try {
      await updateInstallAndRestart();
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e));
      setInstalling(false);
    }
  };

  return (
    <div className="flex flex-wrap items-center justify-between gap-2 border-b border-emerald-500/30 bg-emerald-500/10 px-4 py-2 text-xs text-ink">
      <div className="flex flex-wrap items-center gap-2">
        <span className="inline-block size-2 rounded-full bg-emerald-500" aria-hidden />
        <span className="font-medium">
          {t("Version {version} is downloaded and SHA-256 verified.", { version: st.latest })}
        </span>
        <span className="text-ink-2">
          {t("Your history, memory, knowledge libraries, and scientific packs will be preserved.")}
        </span>
        {err && <span className="text-warn">{err}</span>}
      </div>
      <div className="flex items-center gap-2">
        <button
          type="button"
          onClick={onInstall}
          disabled={installing}
          className="rounded-md bg-accent px-2.5 py-1 text-xs font-medium text-on-accent hover:opacity-90 disabled:opacity-50"
        >
          {installing ? t("Backing up & updating…") : t("Restart & update now")}
        </button>
        <button
          type="button"
          onClick={() => setDismissed(true)}
          className="rounded-md px-2 py-1 text-xs text-soft hover:text-ink"
        >
          {t("Later")}
        </button>
      </div>
    </div>
  );
}
