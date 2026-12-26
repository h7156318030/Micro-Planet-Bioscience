"use client";

import { useCallback, useEffect, useState } from "react";
import {
  getPrefs,
  restartApp,
  saveUpdatePrefs,
  setCloseAction,
  updateApply,
  updateBackupNow,
  updateCancelDownload,
  updateCheck,
  updateDownload,
  updateDownloadInstaller,
  updateInstallAndRestart,
  updatePauseDownload,
  updateResumeDownload,
  updateRollback,
  updateStatus,
  type UpdateInfo,
  type UpdateStatus,
} from "@/lib/api";
import { Card, Segmented, Toggle, btnPrimary, btnSecondaryHover } from "@/components/settings/ui";
import { Markdown } from "@/components/ui/markdown";
import { useI18n } from "@/lib/i18n";

function fmtMb(bytes: number): string {
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

function fmtSpeed(bps?: number): string {
  if (!bps || bps <= 0) return "";
  if (bps >= 1024 * 1024) return `${(bps / (1024 * 1024)).toFixed(1)} MB/s`;
  return `${Math.max(1, Math.round(bps / 1024))} KB/s`;
}

function fmtEta(sec?: number | null): string {
  if (sec == null || sec <= 0) return "";
  if (sec < 60) return `${sec}s`;
  const m = Math.floor(sec / 60);
  const s = sec % 60;
  return `${m}m ${s}s`;
}

function eventLabel(ev: string, t: (k: string) => string): string {
  const map: Record<string, string> = {
    pre_upgrade_backup: "Pre-upgrade data backup",
    installer_downloaded: "Verified installer downloaded",
    install_and_restart: "Silent update & restart",
    applied: "Update applied",
    finished: "Update finished",
    rolled_back: "Rolled back",
  };
  return t(map[ev] ?? ev);
}

/** Autonomous auto-updater (background check + silent SHA-256 download + 1-click zero-data-loss restart & overwrite). */
export function UpdateSection() {
  const { t } = useI18n();
  const [st, setSt] = useState<UpdateStatus | null>(null);
  const [info, setInfo] = useState<UpdateInfo | null>(null);
  const [verified, setVerified] = useState<boolean | null>(null);
  const [accept, setAccept] = useState(false);
  const [busy, setBusy] = useState<string | null>(null);
  const [pendingAction, setPendingAction] = useState<"install-restart" | "apply" | "rollback" | "restart" | null>(null);
  const [closeAction, setCloseActionState] = useState<"ask" | "tray" | "quit">("ask");
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);

  const load = useCallback(
    () =>
      Promise.all([updateStatus(), getPrefs().catch(() => null)])
        .then(([s, pv]) => {
          setSt(s);
          setInfo(s.last_check);
          const ca = pv?.prefs?.close_action;
          if (ca === "ask" || ca === "tray" || ca === "quit") setCloseActionState(ca);
        })
        .catch((e) => setMsg({ ok: false, text: e instanceof Error ? e.message : String(e) })),
    [],
  );

  useEffect(() => {
    void load();
  }, [load]);

  const downloadingInstaller = st?.auto?.phase === "downloading" || st?.auto?.phase === "checking";
  useEffect(() => {
    const ms = downloadingInstaller ? 700 : 2500;
    const timer = setInterval(() => void load(), ms);
    return () => clearInterval(timer);
  }, [downloadingInstaller, load]);

  const run = async (name: string, fn: () => Promise<void>) => {
    setBusy(name);
    setMsg(null);
    try {
      await fn();
    } catch (e) {
      setMsg({ ok: false, text: e instanceof Error ? e.message : String(e) });
    } finally {
      setBusy(null);
    }
  };

  const check = () =>
    run("check", async () => {
      const i = await updateCheck();
      setInfo(i);
      setVerified(null);
      await load();
      setMsg({ ok: true, text: i.available ? t("A newer version is available: {version}", { version: i.latest }) : t("You have the latest version.") });
    });

  const downloadInstaller = (force = false) =>
    run("download-installer", async () => {
      const r = await updateDownloadInstaller(force);
      if (r?.auto) setSt((prev) => (prev ? { ...prev, auto: r.auto } : prev));
      setMsg({ ok: true, text: t("Downloading the verified installer in the background…") });
      await load();
    });

  const pauseDownload = () =>
    run("pause", async () => {
      const r = await updatePauseDownload();
      if (r?.auto) setSt((prev) => (prev ? { ...prev, auto: r.auto } : prev));
      setMsg({ ok: true, text: t("Download paused. Progress is saved and can be resumed anytime.") });
      await load();
    });

  const resumeDownload = () =>
    run("resume", async () => {
      const r = await updateResumeDownload();
      if (r?.auto) setSt((prev) => (prev ? { ...prev, auto: r.auto } : prev));
      setMsg({ ok: true, text: t("Resuming download from saved progress…") });
      await load();
    });

  const cancelDownload = () =>
    run("cancel", async () => {
      const r = await updateCancelDownload();
      if (r?.auto) setSt((prev) => (prev ? { ...prev, auto: r.auto } : prev));
      setMsg({ ok: true, text: t("Download cancelled.") });
      await load();
    });

  const installAndRestart = () => {
    if (pendingAction !== "install-restart") {
      setPendingAction("install-restart");
      return;
    }
    setPendingAction(null);
    void run("install-restart", async () => {
      const ver = st?.auto?.latest || info?.latest || "";
      const r = await updateInstallAndRestart();
      setMsg({
        ok: true,
        text: r.mode === "macos_dmg_opened"
          ? t("Pre-upgrade backup saved ({name}). The macOS disk image has been opened — drag Micro-Planet Bioscience to Applications.", { name: r.backup.name })
          : t("Pre-upgrade backup saved ({name}). Installing v{version} silently and restarting…", { name: r.backup.name, version: ver }),
      });
    });
  };

  const backupNow = () =>
    run("backup", async () => {
      const r = await updateBackupNow();
      setMsg({
        ok: true,
        text: t("Data snapshot saved: {name} ({files} files, {mb})", {
          name: r.backup.name,
          files: r.backup.files_count,
          mb: fmtMb(r.backup.bytes),
        }),
      });
      await load();
    });

  const downloadPatch = () =>
    run("download", async () => {
      const r = await updateDownload();
      setVerified(r.downloaded.verified);
      setMsg({
        ok: true,
        text: r.downloaded.verified
          ? t("Downloaded and checked against its checksum. It is ready to apply.")
          : t("Downloaded. This release has no checksum manifest, so it cannot be verified: accept that below to apply it."),
      });
      await load();
    });

  const applyPatch = () => {
    if (pendingAction !== "apply") {
      setPendingAction("apply");
      return;
    }
    setPendingAction(null);
    void run("apply", async () => {
      const r = await updateApply(accept || verified === true);
      const p = r.pending;
      const steps = [
        t("The program files are replaced. Restart Micro-Planet Bioscience to run the new version."),
        p?.deps_changed ? t("The dependencies changed: run the install script once (install.bat or install.sh).") : "",
        p?.web_changed ? t("The web page changed: run the install script once, or npm run build in the web folder.") : "",
      ].filter(Boolean);
      setMsg({ ok: true, text: steps.join(" ") });
      await load();
    });
  };

  const rollback = () => {
    if (pendingAction !== "rollback") {
      setPendingAction("rollback");
      return;
    }
    setPendingAction(null);
    void run("rollback", async () => {
      const r = await updateRollback();
      setMsg({ ok: true, text: t("Program files restored to {version}. Restart Micro-Planet Bioscience to run it.", { version: r.version }) });
      await load();
    });
  };

  const updatePref = (patch: { auto_check?: boolean; auto_download?: boolean }) =>
    run("prefs", async () => {
      await saveUpdatePrefs(patch);
      await load();
    });

  const restartNow = () => {
    if (pendingAction !== "restart") {
      setPendingAction("restart");
      return;
    }
    setPendingAction(null);
    void run("restart", async () => {
      await restartApp();
      setMsg({ ok: true, text: t("Restarting Micro-Planet Bioscience…") });
    });
  };

  const changeCloseAction = (v: "ask" | "tray" | "quit") =>
    run("close-action", async () => {
      setCloseActionState(v);
      await setCloseAction(v);
      setMsg({ ok: true, text: t("Window close preference saved.") });
    });

  if (!st) return <p className="text-sm text-soft">{msg ? msg.text : t("Loading…")}</p>;
  const auto = st.auto;
  const hasInstallerAsset = Boolean(info?.installer_url || auto?.installer_name);
  const canApplyPatch = !!info?.available && !hasInstallerAsset && (verified === true || accept) && !busy;

  return (
    <div className="space-y-4">
      {msg && (
        <p role="status" className={`rounded-xl border p-3 text-sm ${msg.ok ? "border-accent/40 bg-accent-soft/40 text-accent" : "border-warn/40 bg-warn/10 text-warn"}`}>
          {msg.text}
        </p>
      )}
      {pendingAction && (
        <div role="alertdialog" className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-accent/50 bg-accent-soft/60 p-3.5 text-sm text-ink shadow-xs">
          <p className="min-w-0 flex-1">
            {pendingAction === "install-restart"
              ? t("Install Micro-Planet Bioscience v{version} and restart now? All conversations, memory, knowledge libraries, and installed packs are preserved.", { version: st.auto?.latest || info?.latest || "" })
              : pendingAction === "apply"
                ? t("Replace the program with version {version}? Your settings, keys, memory, results and conversations are kept. The old program is kept so you can roll back.", { version: info?.latest ?? "" })
                : pendingAction === "restart"
                  ? t("Restart Micro-Planet Bioscience now? Running background tasks will pause until the app relaunches.")
                  : t("Go back to the previous program files? Your data is not changed.")}
          </p>
          <div className="flex shrink-0 items-center gap-2">
            <button type="button" onClick={() => setPendingAction(null)} className={btnSecondaryHover}>
              {t("Cancel")}
            </button>
            <button
              type="button"
              onClick={pendingAction === "install-restart" ? installAndRestart : pendingAction === "apply" ? applyPatch : pendingAction === "restart" ? restartNow : rollback}
              disabled={!!busy}
              className={btnPrimary}
            >
              {t("Confirm")}
            </button>
          </div>
        </div>
      )}

      <Card
        title={t("Automatic updates & zero-data-loss guard")}
        hint={t("Checks GitHub Releases in the background, silently downloads and SHA-256 verifies new installers, and backs up your SQLite databases before every upgrade. History, memory, knowledge libraries, skills, and installed packs are never touched.")}
      >
        <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-1 text-sm">
          <dt className="text-soft">{t("Program version")}</dt>
          <dd className="font-mono">v{st.version}</dd>
          <dt className="text-soft">{t("Data format")}</dt>
          <dd className="font-mono">{st.data_schema ?? "—"} ({t("current code writes {n}", { n: st.schema })})</dd>
          <dt className="text-soft">{t("Update source")}</dt>
          <dd className="font-mono">{st.source.repo} · {st.source.channel}</dd>
          {auto && (
            <>
              <dt className="text-soft">{t("Auto-update status")}</dt>
              <dd className="font-medium text-ink">
                {auto.phase === "ready_to_install"
                  ? t("v{version} downloaded & SHA-256 verified — ready to install", { version: auto.latest })
                  : auto.phase === "downloading"
                    ? t("Downloading v{version} ({pct}%)", { version: auto.latest, pct: auto.percent })
                    : auto.phase === "paused"
                      ? t("Paused v{version} ({pct}%) — resumable", { version: auto.latest, pct: auto.percent })
                      : auto.phase === "error"
                        ? t("Download interrupted — ready to resume")
                        : auto.phase === "checking"
                          ? t("Checking…")
                          : auto.phase === "up_to_date"
                            ? t("You have the latest version.")
                            : t("Standing by (checks every 12h)")}
              </dd>
            </>
          )}
        </dl>

        {auto && (
          <div className="mt-4 space-y-2.5 border-t border-line pt-3">
            <Toggle
              checked={auto.prefs.auto_check}
              onChange={(v) => { if (!busy) void updatePref({ auto_check: v }); }}
              label={t("Automatically check for new versions in the background")}
            />
            <Toggle
              checked={auto.prefs.auto_download}
              onChange={(v) => { if (!busy && auto.prefs.auto_check) void updatePref({ auto_download: v }); }}
              label={t("Silently download & SHA-256 verify new installers (prompts one-click restart when ready)")}
            />
          </div>
        )}

        {auto && (auto.phase === "downloading" || auto.phase === "paused" || (auto.phase === "error" && (auto.downloaded_bytes > 0 || auto.error))) && (
          <div className="mt-3 rounded-xl border border-line bg-panel p-3.5 space-y-2.5">
            <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
              <div className="flex flex-wrap items-center gap-2 font-medium text-ink">
                <span className={`inline-block size-2 rounded-full ${auto.phase === "downloading" ? "bg-accent pulse" : auto.phase === "paused" ? "bg-amber-500" : "bg-warn"}`} />
                <span className="font-mono">{auto.installer_name || `v${auto.latest}`}</span>
                {auto.resumable && (
                  <span className="rounded-full bg-accent-soft px-2 py-0.5 text-micro font-medium text-accent">
                    {t("Resumable")}
                  </span>
                )}
              </div>
              <span className="font-mono font-semibold tabular-nums text-ink">{auto.percent.toFixed(1)}%</span>
            </div>
            <div
              role="progressbar"
              aria-label={t("Download progress")}
              aria-valuemin={0}
              aria-valuemax={100}
              aria-valuenow={Math.round(auto.percent)}
              className="h-2.5 w-full overflow-hidden rounded-full bg-codebg"
            >
              <div
                className={`h-full rounded-full transition-all duration-300 ${auto.phase === "error" ? "bg-warn" : auto.phase === "paused" ? "bg-amber-500" : "bg-accent"}`}
                style={{ width: `${Math.max(auto.percent > 0 ? 2 : 0, Math.min(100, auto.percent))}%` }}
              />
            </div>
            <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-soft tabular-nums">
              <span>
                {fmtMb(auto.downloaded_bytes)} / {auto.total_bytes > 0 ? fmtMb(auto.total_bytes) : "…"}
                {auto.phase === "downloading" && fmtSpeed(auto.speed_bps) ? ` · ${fmtSpeed(auto.speed_bps)}` : ""}
                {auto.phase === "downloading" && fmtEta(auto.eta_seconds) ? ` · ${t("ETA")} ${fmtEta(auto.eta_seconds)}` : ""}
                {auto.phase === "paused" ? ` · ${t("Paused")}` : ""}
                {auto.retries && auto.retries > 0 && auto.phase === "downloading" ? ` · ${t("Retry {n}", { n: auto.retries })}` : ""}
              </span>
              <div className="flex items-center gap-2">
                {auto.phase === "downloading" ? (
                  <button type="button" onClick={pauseDownload} disabled={!!busy} className="rounded-md border border-line bg-card px-2.5 py-1 text-xs font-medium text-ink hover:border-accent disabled:opacity-50">
                    {t("Pause")}
                  </button>
                ) : (
                  <button type="button" onClick={resumeDownload} disabled={!!busy} className="rounded-md bg-accent px-2.5 py-1 text-xs font-medium text-on-accent hover:opacity-90 disabled:opacity-50">
                    {t("Resume download")}
                  </button>
                )}
                <button type="button" onClick={cancelDownload} disabled={!!busy} className="rounded-md border border-line bg-card px-2.5 py-1 text-xs text-soft hover:border-warn hover:text-warn disabled:opacity-50">
                  {t("Cancel")}
                </button>
              </div>
            </div>
            {auto.phase === "error" && auto.error && (
              <p className="rounded-md border border-warn/30 bg-warn/5 px-2.5 py-1.5 text-xs text-warn">
                {auto.error}
              </p>
            )}
          </div>
        )}

        {auto?.phase === "ready_to_install" && (
          <div className="mt-3 flex flex-wrap items-center justify-between gap-2 rounded-lg border border-emerald-500/30 bg-emerald-500/10 p-3 text-sm">
            <div>
              <p className="font-medium text-ink">
                {t("Version {version} is downloaded and SHA-256 verified.", { version: auto.latest })}
              </p>
              <p className="text-xs text-soft">
                {t("A pre-upgrade backup snapshot is created automatically before silent overwrite and restart.")}
              </p>
            </div>
            <button type="button" onClick={installAndRestart} disabled={!!busy} className={btnPrimary}>
              {busy === "install-restart" ? t("Backing up & updating…") : t("Restart & update now")}
            </button>
          </div>
        )}

        {st.pending && (
          <div className="mt-3 flex flex-wrap items-center justify-between gap-2.5 rounded-xl border border-warn/50 bg-warn/5 p-3 text-sm text-warn">
            <p className="min-w-0 flex-1">
              {t("An update to {version} is in place. Restart Micro-Planet Bioscience to run it.", { version: st.pending.to })}
            </p>
            <button type="button" onClick={restartNow} disabled={!!busy} className={btnPrimary}>
              {busy === "restart" ? t("Restarting…") : t("Restart now")}
            </button>
          </div>
        )}

        <div className="mt-4 flex flex-wrap gap-2">
          <button type="button" onClick={check} disabled={!!busy} className={btnSecondaryHover}>
            {busy === "check" ? t("Checking…") : t("Check for updates")}
          </button>
          {auto?.phase !== "downloading" && auto?.phase !== "paused" && auto?.phase !== "ready_to_install" && (
            <button type="button" onClick={() => void downloadInstaller(true)} disabled={!!busy} className={btnSecondaryHover}>
              {info?.available ? t("Download verified installer") : t("Download / repair installer")}
            </button>
          )}
          <button type="button" onClick={backupNow} disabled={!!busy} className={btnSecondaryHover}>
            {busy === "backup" ? t("Backing up…") : t("Back up data snapshot now")}
          </button>
          <button type="button" onClick={restartNow} disabled={!!busy} className={btnSecondaryHover}>
            {busy === "restart" ? t("Restarting…") : t("Restart now")}
          </button>
          {st.snapshots.length > 0 && (
            <button type="button" onClick={rollback} disabled={!!busy} className="rounded-lg border border-line bg-card px-3.5 py-1.5 text-sm text-ink hover:border-warn disabled:opacity-50">
              {t("Roll back to the previous version")}
            </button>
          )}
        </div>

        {st.backups && st.backups.length > 0 && (
          <div className="mt-3 border-t border-line pt-2.5">
            <p className="text-xs font-medium text-soft">{t("Protected pre-upgrade data snapshots")}</p>
            <ul className="mt-1 space-y-0.5 text-xs font-mono text-soft">
              {st.backups.slice().reverse().map((b) => (
                <li key={b}>✓ {b}</li>
              ))}
            </ul>
          </div>
        )}
      </Card>

      {info && info.available && (
        <Card title={t("Version {version} is available", { version: info.latest })} hint={info.name}>
            <>
              <div className="space-y-3">
                {hasInstallerAsset ? (
                  <div className="flex flex-wrap items-center gap-2">
                    {auto?.phase === "downloading" ? (
                      <>
                        <button type="button" onClick={pauseDownload} disabled={!!busy} className={btnSecondaryHover}>
                          {t("Pause")} ({auto.percent.toFixed(0)}%)
                        </button>
                        <button type="button" onClick={cancelDownload} disabled={!!busy} className="rounded-md border border-line px-3 py-1.5 text-sm text-soft hover:border-warn hover:text-warn disabled:opacity-50">
                          {t("Cancel")}
                        </button>
                      </>
                    ) : auto?.phase === "paused" || (auto?.phase === "error" && auto.downloaded_bytes > 0) ? (
                      <>
                        <button type="button" onClick={resumeDownload} disabled={!!busy} className={btnPrimary}>
                          {t("Resume download")} ({auto.percent.toFixed(0)}%)
                        </button>
                        <button type="button" onClick={cancelDownload} disabled={!!busy} className={btnSecondaryHover}>
                          {t("Cancel")}
                        </button>
                      </>
                    ) : (
                      <button type="button" onClick={() => void downloadInstaller(false)} disabled={!!busy || auto?.phase === "ready_to_install"} className={btnSecondaryHover}>
                        {auto?.phase === "ready_to_install"
                          ? t("Downloaded & verified")
                          : t("Download verified installer")}
                      </button>
                    )}
                    {auto?.phase === "ready_to_install" && (
                      <button type="button" onClick={installAndRestart} disabled={!!busy} className={btnPrimary}>
                        {t("Restart & update now")}
                      </button>
                    )}
                  </div>
                ) : (
                  <>
                    <button type="button" onClick={downloadPatch} disabled={!!busy} className={btnSecondaryHover}>
                      {busy === "download" ? t("Downloading…") : t("Download and check")}
                    </button>
                    {verified === false && (
                      <label className="flex items-start gap-2 text-sm">
                        <input type="checkbox" checked={accept} onChange={(e) => setAccept(e.target.checked)} />
                        <span>{t("I accept that this release cannot be verified by a checksum, and I want to apply it anyway.")}</span>
                      </label>
                    )}
                    <button type="button" onClick={applyPatch} disabled={!canApplyPatch} className={btnPrimary}>
                      {busy === "apply" ? t("Applying…") : t("Apply the update")}
                    </button>
                  </>
                )}
              </div>
              {info.notes && (
                <div className="md mt-4 max-h-80 overflow-auto rounded-xl border border-line bg-panel px-4 py-3 text-sm">
                  <Markdown>{info.notes}</Markdown>
                </div>
              )}
              {info.page && (
                <a href={info.page} target="_blank" rel="noreferrer" className="mt-2 inline-block text-xs text-accent hover:underline">
                  {t("Release page")}
                </a>
              )}
            </>
        </Card>
      )}

      <Card
        title={t("When closing the desktop window")}
        hint={t("Choose whether clicking the window close button asks every time, minimizes Micro-Planet Bioscience to the system tray, or quits completely.")}
      >
        <p className="text-xs text-soft">
          {t("Minimize to tray keeps running research tasks and the proactive agent active in the background.")}
        </p>
        <Segmented
          label={t("When closing the desktop window")}
          value={closeAction}
          onChange={(v) => { if (!busy) void changeCloseAction(v); }}
          options={[
            { id: "ask", label: t("Ask every time") },
            { id: "tray", label: t("Minimize to tray") },
            { id: "quit", label: t("Quit completely") },
          ]}
        />
      </Card>

      <Card title={t("Update history")} hint={t("Every check, download, backup, and update is logged here.")}>
        {st.history.length === 0 ? (
          <p className="text-sm text-soft">{t("No updates yet.")}</p>
        ) : (
          <ul className="space-y-1 text-xs">
            {st.history
              .slice()
              .reverse()
              .map((h, i) => (
                <li key={i} className="font-mono">
                  {new Date(h.at * 1000).toLocaleString()} · {eventLabel(h.event, t)}
                  {h.from ? ` · ${h.from} → ${h.to}` : ""}
                </li>
              ))}
          </ul>
        )}
      </Card>
    </div>
  );
}
