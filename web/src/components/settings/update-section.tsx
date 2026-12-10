"use client";

import { useEffect, useState } from "react";
import { updateApply, updateCheck, updateDownload, updateRollback, updateStatus, type UpdateInfo, type UpdateStatus } from "@/lib/api";
import { Card, btnPrimary, btnSecondaryHover } from "@/components/settings/ui";
import { useI18n } from "@/lib/i18n";

/** Software updates in place: check, download and verify, apply with your confirmation, roll back. Your data is never touched. */
export function UpdateSection() {
  const { t } = useI18n();
  const [st, setSt] = useState<UpdateStatus | null>(null);
  const [info, setInfo] = useState<UpdateInfo | null>(null);
  const [verified, setVerified] = useState<boolean | null>(null);
  const [accept, setAccept] = useState(false);
  const [busy, setBusy] = useState<string | null>(null);
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);

  const load = () =>
    updateStatus()
      .then((s) => {
        setSt(s);
        setInfo(s.last_check);
      })
      .catch((e) => setMsg({ ok: false, text: e instanceof Error ? e.message : String(e) }));

  useEffect(() => {
    load();
  }, []);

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

  const download = () =>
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

  const apply = () =>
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

  if (!st) return <p className="text-sm text-soft">{msg ? msg.text : t("Loading…")}</p>;
  const canApply = !!info?.available && (verified === true || accept) && !busy;

  return (
    <div className="space-y-4">
      {msg && (
        <p role="status" className={`rounded-lg border p-2.5 text-sm ${msg.ok ? "border-accent/50 text-accent" : "border-warn/50 text-warn"}`}>
          {msg.text}
        </p>
      )}
      <Card title={t("This version")} hint={t("Updates replace the program files in place. Your settings, keys, memory, work log, skills, conversations and results are never changed by an update.")}>
        <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-1 text-sm">
          <dt className="text-soft">{t("Program version")}</dt>
          <dd className="font-mono">{st.version}</dd>
          <dt className="text-soft">{t("Data format")}</dt>
          <dd className="font-mono">{st.data_schema ?? "—"} ({t("current code writes {n}", { n: st.schema })})</dd>
          <dt className="text-soft">{t("Update source")}</dt>
          <dd className="font-mono">{st.source.repo} · {st.source.channel}</dd>
        </dl>
        {st.pending && (
          <p className="mt-3 rounded-md border border-warn/50 p-2 text-sm text-warn">
            {t("An update to {version} is in place. Restart Micro-Planet Bioscience to run it.", { version: st.pending.to })}
          </p>
        )}
        <div className="mt-4 flex flex-wrap gap-2">
          <button type="button" onClick={check} disabled={!!busy} className={btnSecondaryHover}>
            {busy === "check" ? t("Checking…") : t("Check for updates")}
          </button>
          {st.snapshots.length > 0 && (
            <button type="button" onClick={rollback} disabled={!!busy} className="rounded-md border border-line px-3 py-1.5 text-sm hover:border-warn disabled:opacity-50">
              {t("Roll back to the previous version")}
            </button>
          )}
        </div>
      </Card>

      {info && (
        <Card title={info.available ? t("Version {version} is available", { version: info.latest }) : t("Up to date")} hint={info.name}>
          {info.available && (
            <>
              <div className="space-y-3">
                <button type="button" onClick={download} disabled={!!busy} className={btnSecondaryHover}>
                  {busy === "download" ? t("Downloading…") : t("Download and check")}
                </button>
                {verified === false && (
                  <label className="flex items-start gap-2 text-sm">
                    <input type="checkbox" checked={accept} onChange={(e) => setAccept(e.target.checked)} />
                    <span>{t("I accept that this release cannot be verified by a checksum, and I want to apply it anyway.")}</span>
                  </label>
                )}
                <button type="button" onClick={apply} disabled={!canApply} className={btnPrimary}>
                  {busy === "apply" ? t("Applying…") : t("Apply the update")}
                </button>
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

      <Card title={t("Update history")} hint={t("Every check, download and change of program files is written here.")}>
        {st.history.length === 0 ? (
          <p className="text-sm text-soft">{t("No updates yet.")}</p>
        ) : (
          <ul className="space-y-1 text-xs">
            {st.history
              .slice()
              .reverse()
              .map((h, i) => (
                <li key={i} className="font-mono">
                  {new Date(h.at * 1000).toLocaleString()} · {h.event}
                  {h.from ? ` · ${h.from} → ${h.to}` : ""}
                </li>
              ))}
          </ul>
        )}
      </Card>
    </div>
  );
}
