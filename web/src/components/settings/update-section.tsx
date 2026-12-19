"use client";

import { useCallback, useEffect, useState } from "react";
import {
  saveUpdatePrefs,
  updateApply,
  updateBackupNow,
  updateCheck,
  updateDownload,
  updateDownloadInstaller,
  updateInstallAndRestart,
  updateRollback,
  updateStatus,
  type UpdateInfo,
  type UpdateStatus,
} from "@/lib/api";
import { Card, Toggle, btnPrimary, btnSecondaryHover } from "@/components/settings/ui";
import { useI18n } from "@/lib/i18n";

function fmtMb(bytes: number): string {
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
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
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);

  const load = useCallback(
    () =>
      updateStatus()
        .then((s) => {
          setSt(s);
          setInfo(s.last_check);
        })
        .catch((e) => setMsg({ ok: false, text: e instanceof Error ? e.message : String(e) })),
    [],
  );

  useEffect(() => {
    void load();
  }, [load]);

  const downloadingInstaller = st?.auto?.phase === "downloading" || st?.auto?.phase === "checking";
  useEffect(() => {
    if (!downloadingInstaller) return;
    const timer = setInterval(() => void load(), 1500);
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

  const downloadInstaller = () =>
    run("download-installer", async () => {
      await updateDownloadInstaller();
      setMsg({ ok: true, text: t("Downloading the verified installer in the background…") });
      await load();
    });

  const installAndRestart = () =>
    run("install-restart", async () => {
      const ver = st?.auto?.latest || info?.latest || "";
      if (!window.confirm(t("Install Micro-Planet Bioscience v{version} and restart now? All conversations, memory, knowledge libraries, and installed packs are preserved.", { version: ver }))) {
        return;
      }
      const r = await updateInstallAndRestart();
      setMsg({
        ok: true,
        text: r.mode === "macos_dmg_opened"
          ? t("Pre-upgrade backup saved ({name}). The macOS disk image has been opened — drag Micro-Planet Bioscience to Applications.", { name: r.backup.name })
          : t("Pre-upgrade backup saved ({name}). Installing v{version} silently and restarting…", { name: r.backup.name, version: ver }),
      });
    });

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

  const applyPatch = () =>
    run("apply", async () => {
      if (!window.confirm(t("Replace the program with version {version}? Your settings, keys, memory, results and conversations are kept. The old program is kept so you can roll back.", { version: info?.latest ?? "" }))) return;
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

  const rollback = () =>
    run("rollback", async () => {
      if (!window.confirm(t("Go back to the previous program files? Your data is not changed."))) return;
      const r = await updateRollback();
      setMsg({ ok: true, text: t("Program files restored to {version}. Restart Micro-Planet Bioscience to run it.", { version: r.version }) });
      await load();
    });

  const updatePref = (patch: { auto_check?: boolean; auto_download?: boolean }) =>
    run("prefs", async () => {
      await saveUpdatePrefs(patch);
      await load();
    });

  if (!st) return <p className="text-sm text-soft">{msg ? msg.text : t("Loading…")}</p>;
  const auto = st.auto;
  const hasInstallerAsset = Boolean(info?.installer_url || auto?.installer_name);
  const canApplyPatch = !!info?.available && !hasInstallerAsset && (verified === true || accept) && !busy;

  return (
    <div className="space-y-4">
      {msg && (
        <p role="status" className={`rounded-lg border p-2.5 text-sm ${msg.ok ? "border-accent/50 text-accent" : "border-warn/50 text-warn"}`}>
          {msg.text}
        </p>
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

        {auto?.phase === "downloading" && (
          <div className="mt-3 space-y-1">
            <div className="h-2 w-full overflow-hidden rounded-full bg-paper-2">
              <div className="h-full bg-accent transition-all" style={{ width: `${Math.max(2, auto.percent)}%` }} />
            </div>
            <p className="text-xs text-soft tabular-nums">
              {auto.installer_name} · {fmtMb(auto.downloaded_bytes)} / {auto.total_bytes > 0 ? fmtMb(auto.total_bytes) : "…"} ({auto.percent}%)
            </p>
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
          <p className="mt-3 rounded-md border border-warn/50 p-2 text-sm text-warn">
            {t("An update to {version} is in place. Restart Micro-Planet Bioscience to run it.", { version: st.pending.to })}
          </p>
        )}

        <div className="mt-4 flex flex-wrap gap-2">
          <button type="button" onClick={check} disabled={!!busy} className={btnSecondaryHover}>
            {busy === "check" ? t("Checking…") : t("Check for updates")}
          </button>
          <button type="button" onClick={backupNow} disabled={!!busy} className={btnSecondaryHover}>
            {busy === "backup" ? t("Backing up…") : t("Back up data snapshot now")}
          </button>
          {st.snapshots.length > 0 && (
            <button type="button" onClick={rollback} disabled={!!busy} className="rounded-md border border-line px-3 py-1.5 text-sm hover:border-warn disabled:opacity-50">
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

      {info && (
        <Card title={info.available ? t("Version {version} is available", { version: info.latest }) : t("Up to date")} hint={info.name}>
          {info.available && (
            <>
              <div className="space-y-3">
                {hasInstallerAsset ? (
                  <div className="flex flex-wrap items-center gap-2">
                    <button type="button" onClick={downloadInstaller} disabled={!!busy || downloadingInstaller || auto?.phase === "ready_to_install"} className={btnSecondaryHover}>
                      {downloadingInstaller
                        ? t("Downloading…")
                        : auto?.phase === "ready_to_install"
                          ? t("Downloaded & verified")
                          : t("Download verified installer")}
                    </button>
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
              {info.notes && <pre className="mt-4 max-h-72 overflow-auto whitespace-pre-wrap rounded-md bg-codebg p-3 text-xs">{info.notes}</pre>}
              {info.page && (
                <a href={info.page} target="_blank" rel="noreferrer" className="mt-2 inline-block text-xs text-accent hover:underline">
                  {t("Release page")}
                </a>
              )}
            </>
          )}
        </Card>
      )}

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
