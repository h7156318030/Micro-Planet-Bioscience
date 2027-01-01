"use client";

import { useEffect, useState } from "react";
import { usePathname } from "next/navigation";
import { getAutoUpdate, updateCancelDownload, updateInstallAndRestart, updatePauseDownload, updateResumeDownload, type AutoUpdateState } from "@/lib/api";
import { useI18n } from "@/lib/i18n";

/** Non-intrusive global update bar shown whenever a new release is downloading, paused, or SHA-256 verified and ready. */
export function UpdateBanner() {
  const { t } = useI18n();
  const pathname = usePathname();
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
    const t0 = setTimeout(poll, 2000);
    const interval = setInterval(poll, st?.phase === "downloading" ? 1200 : 25000);
    return () => {
      alive = false;
      clearTimeout(t0);
      clearInterval(interval);
    };
  }, [st?.phase]);

  if (dismissed || !st || !st.latest) return null;
  if (st.phase !== "ready_to_install" && st.phase !== "downloading" && st.phase !== "paused") return null;
  if (st.phase === "ready_to_install" && pathname === "/settings") return null;

  const onInstall = async () => {
    if (!window.confirm(t("Open the downloaded Micro-Planet Bioscience v{version} installer? All conversations, memory, knowledge libraries, and installed packs are preserved.", { version: st.latest }))) {
      return;
    }
    setInstalling(true);
    setErr("");
    try {
      await updateInstallAndRestart();
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e));
    } finally {
      setInstalling(false);
    }
  };

  if (st.phase === "downloading" || st.phase === "paused") {
    const mbDone = (st.downloaded_bytes / (1024 * 1024)).toFixed(1);
    const mbTot = st.total_bytes > 0 ? (st.total_bytes / (1024 * 1024)).toFixed(1) : "…";
    const spd = st.speed_bps && st.speed_bps > 0 ? `${(st.speed_bps / (1024 * 1024)).toFixed(1)} MB/s` : "";
    return (
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-accent/25 bg-accent-soft/60 px-4 py-1.5 text-xs text-ink">
        <div className="flex flex-wrap items-center gap-2.5">
          <span className={`inline-block size-2 rounded-full ${st.phase === "downloading" ? "bg-accent pulse" : "bg-amber-500"}`} aria-hidden />
          <span className="font-medium">
            {st.phase === "downloading"
              ? t("Downloading v{version} ({pct}%)", { version: st.latest, pct: st.percent.toFixed(0) })
              : t("Paused v{version} ({pct}%) — resumable", { version: st.latest, pct: st.percent.toFixed(0) })}
          </span>
          <span className="font-mono text-soft tabular-nums">
            {mbDone} / {mbTot} MB{spd ? ` · ${spd}` : ""}
          </span>
          <div
            role="progressbar"
            aria-label={t("Download progress")}
            aria-valuemin={0}
            aria-valuemax={100}
            aria-valuenow={Math.round(st.percent)}
            className="h-1.5 w-24 overflow-hidden rounded-full bg-codebg"
          >
            <div className="h-full bg-accent transition-all duration-300" style={{ width: `${Math.max(2, st.percent)}%` }} />
          </div>
        </div>
        <div className="flex items-center gap-1.5">
          {st.phase === "downloading" ? (
            <button type="button" onClick={() => void updatePauseDownload().then((r) => setSt(r.auto))} className="rounded-md border border-line bg-card px-2 py-0.5 text-xs text-ink hover:border-accent">
              {t("Pause")}
            </button>
          ) : (
            <button type="button" onClick={() => void updateResumeDownload().then((r) => setSt(r.auto))} className="rounded-md bg-accent px-2 py-0.5 text-xs font-medium text-on-accent hover:opacity-90">
              {t("Resume download")}
            </button>
          )}
          <button type="button" onClick={() => void updateCancelDownload().then((r) => setSt(r.auto))} className="rounded-md border border-line bg-card px-2 py-0.5 text-xs text-soft hover:border-warn hover:text-warn">
            {t("Cancel")}
          </button>
          <button type="button" onClick={() => setDismissed(true)} className="rounded-md px-2 py-0.5 text-xs text-soft hover:text-ink">
            {t("Later")}
          </button>
        </div>
      </div>
    );
  }

  return (
    <div className="flex flex-wrap items-center justify-between gap-2 border-b border-emerald-500/30 bg-emerald-500/10 px-4 py-2 text-xs text-ink">
      <div className="flex flex-wrap items-center gap-2">
        <span className="inline-block size-2 rounded-full bg-emerald-500" aria-hidden />
        <span className="font-medium">
          {t("Version {version} is downloaded and SHA-256 verified.", { version: st.latest })}
        </span>
        <span className="text-soft">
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
          {installing ? t("Opening installer…") : t("Open installer to update")}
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
