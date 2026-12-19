"use client";

import { useCallback, useEffect, useState } from "react";
import {
  getOptional,
  installOptional,
  installOptionalCli,
  installOptionalPack,
  mountOptionalFolder,
  previewOptional,
  setOptionalBootstrap,
  type OptionalListing,
  type OptionalPack,
} from "@/lib/api";
import { useI18n } from "@/lib/i18n";
import { Toggle, btnPrimary, btnSecondary, inputCls } from "@/components/settings/ui";

const NL = String.fromCharCode(10);

/** The packages and programs of the open-source Biomni that this Windows version does not ship, as a list to choose from: tick, preview what would be installed, confirm. */
export function OptionalCard() {
  const { lang, t } = useI18n();
  const [data, setData] = useState<OptionalListing | null>(null);
  const [error, setError] = useState("");
  const [picked, setPicked] = useState<string[]>([]);
  const [preview, setPreview] = useState<string>("");
  const [busy, setBusy] = useState(false);
  const [folder, setFolder] = useState("");
  const [mirror, setMirror] = useState<string>(() => (lang === "zh" ? "tuna" : "official"));

  const load = useCallback(() => {
    getOptional()
      .then((d) => {
        setData(d);
        setError("");
      })
      .catch((e) => setError(e instanceof Error ? e.message : String(e)));
  }, []);
  useEffect(() => {
    const timer = setTimeout(load, 0);
    return () => clearTimeout(timer);
  }, [load]);
  const job = data?.jobs.python;
  const anyCliRunning = Object.entries(data?.jobs ?? {}).some(([k, v]) => k.startsWith("cli:") && v.state === "running");
  const running = job?.state === "running" || anyCliRunning || data?.bootstrap?.phase === "installing";
  useEffect(() => {
    if (!running) return;
    const timer = setInterval(load, 3000);
    return () => clearInterval(timer);
  }, [running, load]);

  const toggle = (id: string) => {
    setPreview("");
    setPicked((cur) => (cur.includes(id) ? cur.filter((x) => x !== id) : [...cur, id]));
  };
  const doPreview = () => {
    setBusy(true);
    setPreview("");
    previewOptional(picked, mirror)
      .then((r) => setPreview(r.ok ? `${t("pip would add")}: ${r.would_install.join(", ") || t("nothing new")}` : r.output))
      .catch((e) => setPreview(e instanceof Error ? e.message : String(e)))
      .finally(() => setBusy(false));
  };
  const doInstall = () => {
    const names = data?.python.filter((p) => picked.includes(p.id)).map((p) => `pip install ${p.pip}`) ?? [];
    if (!window.confirm([t("Install these packages into this app's own Python environment?"), "", ...names].join(NL))) return;
    installOptional(picked, mirror)
      .then(() => {
        setPicked([]);
        setPreview("");
        load();
      })
      .catch((e) => setError(e instanceof Error ? e.message : String(e)));
  };
  const doInstallPack = (pack: OptionalPack) => {
    const missing = pack.missing_packages.join(", ");
    const msg = [
      t("Install scientific pack “{title}” (~{mb} MB)?", { title: t(pack.title), mb: pack.download_mb }),
      "",
      `${t("Packages to install")}: ${missing}`,
      t("Saved in your local data folder so they stay installed across app upgrades."),
    ].join(NL);
    if (!window.confirm(msg)) return;
    installOptionalPack(pack.id, mirror)
      .then(() => load())
      .catch((e) => setError(e instanceof Error ? e.message : String(e)));
  };
  const mount = (add: boolean, path: string) => {
    mountOptionalFolder(path, add)
      .then(() => {
        setFolder("");
        load();
      })
      .catch((e) => setError(e instanceof Error ? e.message : String(e)));
  };
  const toggleBootstrap = (enabled: boolean) => {
    setOptionalBootstrap(enabled)
      .then(() => load())
      .catch((e) => setError(e instanceof Error ? e.message : String(e)));
  };
  const doInstallCli = (toolId: string, title: string) => {
    if (!window.confirm(t("Download and install {title} into your persistent tools folder?", { title }))) return;
    installOptionalCli(toolId)
      .then(() => load())
      .catch((e) => setError(e instanceof Error ? e.message : String(e)));
  };

  if (error) return <p className="text-sm text-warn">{error}</p>;
  if (!data) return <p className="text-sm text-soft">{t("Loading…")}</p>;
  return (
    <div className="space-y-5 text-sm">
      {data.bootstrap && (
        <div className="rounded-xl border border-line bg-paper-2/50 p-3 space-y-2">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <p className="text-xs font-semibold text-ink">{t("Silent background scientific pack setup")}</p>
              <p className="text-xs text-soft">
                {data.bootstrap.phase === "installing"
                  ? t("Silently installing core scientific pack in background: {pack}", { pack: data.bootstrap.current_pack })
                  : data.bootstrap.phase === "ready"
                    ? t("Core scientific and Office packs are ready and persisted across upgrades.")
                    : t("Automatically installs essential plotting, statistics, and Office/PDF packs silently in the background using Rust uv.")}
              </p>
            </div>
            <Toggle
              checked={data.bootstrap.enabled}
              onChange={toggleBootstrap}
              label={t("Auto-install in background")}
            />
          </div>
          {data.bootstrap.error && <p className="text-xs text-warn">{data.bootstrap.error}</p>}
        </div>
      )}

      {data.packs && data.packs.length > 0 && (
        <div className="space-y-2.5">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <p className="text-xs font-medium text-ink">{t("Recommended scientific extension packs")}</p>
              <p className="text-xs text-soft">
                {t("Install on demand into your data folder. Installed packs stay ready across app upgrades.")}
              </p>
            </div>
            {data.mirrors && data.mirrors.length > 0 && (
              <label className="flex items-center gap-1.5 text-xs text-soft">
                <span>{t("Download source")}</span>
                <select value={mirror} onChange={(e) => setMirror(e.target.value)} className={`${inputCls} !w-auto py-1 text-xs`}>
                  {data.mirrors.map((m) => (
                    <option key={m.id} value={m.id}>{t(m.label)}</option>
                  ))}
                </select>
              </label>
            )}
          </div>
          <ul className="grid gap-2.5 md:grid-cols-3">
            {data.packs.map((pack) => (
              <li key={pack.id} className="flex flex-col justify-between rounded-xl border border-line bg-card p-3">
                <div>
                  <div className="flex items-start justify-between gap-2">
                    <span className="font-medium leading-snug">{t(pack.title)}</span>
                    {pack.installed ? (
                      <span className="shrink-0 rounded bg-accent-soft px-1.5 py-0.5 text-[11px] font-medium text-accent">{t("Installed")}</span>
                    ) : pack.partial ? (
                      <span className="shrink-0 rounded bg-codebg px-1.5 py-0.5 text-[11px] text-soft">
                        {pack.installed_packages.length}/{pack.packages.length}
                      </span>
                    ) : (
                      <span className="shrink-0 rounded bg-codebg px-1.5 py-0.5 text-[11px] text-soft">~{pack.download_mb} MB</span>
                    )}
                  </div>
                  <p className="mt-1 text-xs text-soft">{t(pack.why)}</p>
                  <div className="mt-2 flex flex-wrap gap-1">
                    {pack.packages.map((pkg) => {
                      const has = pack.installed_packages.includes(pkg);
                      return (
                        <span key={pkg} className={`rounded px-1.5 py-0.5 text-[11px] ${has ? "bg-accent-soft text-accent" : "bg-codebg text-soft"}`}>
                          {has ? "✓ " : ""}{pkg}
                        </span>
                      );
                    })}
                  </div>
                </div>
                <div className="mt-3">
                  <button
                    type="button"
                    className={pack.installed ? btnSecondary : btnPrimary}
                    disabled={running || pack.installed}
                    onClick={() => doInstallPack(pack)}
                  >
                    {pack.installed
                      ? t("Ready")
                      : running
                        ? t("Installing…")
                        : pack.partial
                          ? t("Install remaining ({n})", { n: pack.missing_packages.length })
                          : t("Install pack")}
                  </button>
                </div>
              </li>
            ))}
          </ul>
          {job && <pre className={`max-h-48 overflow-auto rounded bg-codebg p-2 text-[11px] ${job.state === "failed" ? "text-warn" : ""}`}>{job.log.join(NL)}</pre>}
        </div>
      )}

      <p className="text-xs text-soft">
        {t("The open-source Biomni installs these with conda and shell scripts. Tick what you want, press Preview to see exactly what pip would add (nothing is installed by a preview), then Install.")}
      </p>
      <div>
        <p className="mb-1 text-xs font-medium text-soft">{t("Python packages")}</p>
        <ul className="space-y-1.5">
          {data.python.map((p) => (
            <li key={p.id} className="rounded-lg border border-line p-2">
              <label className="flex items-start gap-2">
                <input type="checkbox" className="mt-1" disabled={p.installed || running} checked={picked.includes(p.id)} onChange={() => toggle(p.id)} aria-label={p.title} />
                <span className="min-w-0 flex-1">
                  <span className="flex flex-wrap items-center justify-between gap-2">
                    <span className="font-medium">{p.title}</span>
                    {p.installed && <span className="rounded bg-accent-soft px-1.5 text-xs text-accent">{t("Installed")} {p.version}</span>}
                  </span>
                  <span className="block text-xs text-soft">{t(p.why)}</span>
                  {p.note && <span className="block text-xs text-soft">{t(p.note)}</span>}
                </span>
              </label>
            </li>
          ))}
        </ul>
        <div className="mt-2 flex flex-wrap items-center gap-2">
          <button type="button" className={btnSecondary} disabled={busy || running || picked.length === 0} onClick={doPreview}>
            {busy ? t("Checking…") : t("Preview")}
          </button>
          <button type="button" className={btnSecondary} disabled={running || picked.length === 0} onClick={doInstall}>
            {running ? t("Running…") : t("Install")} {picked.length > 0 && `(${picked.length})`}
          </button>
        </div>
        {preview && <pre className="mt-2 max-h-40 overflow-auto whitespace-pre-wrap rounded bg-codebg p-2 text-[11px]">{preview}</pre>}
        {job && <pre className={`mt-2 max-h-48 overflow-auto rounded bg-codebg p-2 text-[11px] ${job.state === "failed" ? "text-warn" : ""}`}>{job.log.join(NL)}</pre>}
      </div>

      <div>
        <p className="mb-1 text-xs font-medium text-soft">{t("Not available on Windows (listed so you know why)")}</p>
        <ul className="space-y-1 text-xs">
          {data.unavailable.map((u) => (
            <li key={u.id} className="rounded-lg border border-line p-2">
              <span className="font-medium">{u.title}</span> <span className="text-soft">· {t(u.why)}</span>
              <span className="block text-soft">{t(u.reason)} {t(u.way)}</span>
            </li>
          ))}
        </ul>
      </div>

      <div>
        <p className="mb-1 text-xs font-medium text-soft">{t("Programs (command line)")}</p>
        <p className="mb-1 text-xs text-soft">
          {t("Supported Windows bioinformatics tools can be installed with one click directly into your persistent tools folder. Others can be downloaded from their official pages and mounted below.")}
        </p>
        <ul className="space-y-1 text-xs">
          {data.cli.map((c) => {
            const cjob = data.jobs[`cli:${c.id}`];
            const cRunning = cjob?.state === "running";
            return (
              <li key={c.id} className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-line p-2">
                <span className="min-w-0">
                  <span className="font-medium">{c.title}</span> <span className="text-soft">· {t(c.why)}</span>
                  {c.windows !== "yes" && <span className="block text-soft">{t("No Windows build: use it inside WSL.")}</span>}
                  {cjob && cjob.log.length > 0 && (
                    <span className={`block text-[11px] ${cjob.state === "failed" ? "text-warn" : "text-accent"}`}>
                      {cjob.log[cjob.log.length - 1]}
                    </span>
                  )}
                </span>
                <span className="flex items-center gap-2">
                  {c.found ? (
                    <span className="rounded bg-accent-soft px-1.5 py-0.5 text-accent">{t("found")}</span>
                  ) : (
                    <>
                      <span className="text-soft">{t("not found")}</span>
                      {c.auto_url && (
                        <button
                          type="button"
                          disabled={cRunning || running}
                          onClick={() => doInstallCli(c.id, c.title)}
                          className="rounded-md border border-accent/50 bg-accent-soft px-2 py-0.5 text-[11px] font-medium text-accent hover:bg-accent hover:text-on-accent disabled:opacity-50"
                        >
                          {cRunning ? t("Installing…") : t("One-click install")}
                        </button>
                      )}
                    </>
                  )}
                  <a href={c.page} target="_blank" rel="noreferrer" className="text-accent underline">{t("Official page ↗")}</a>
                </span>
              </li>
            );
          })}
        </ul>
        <div className="mt-2 flex gap-2">
          <input value={folder} onChange={(e) => setFolder(e.target.value)} placeholder={t("Folder with the programs, e.g. D:\\bio-tools")} aria-label={t("Programs folder")} className={`${inputCls} min-w-0 flex-1`} />
          <button type="button" className={btnSecondary} disabled={!folder.trim()} onClick={() => mount(true, folder.trim())}>
            {t("Mount")}
          </button>
        </div>
        {data.folders.length > 0 && (
          <ul className="mt-2 space-y-1 text-xs">
            {data.folders.map((f) => (
              <li key={f} className="flex items-center justify-between gap-2">
                <code className="break-all rounded bg-codebg px-1">{f}</code>
                <button type="button" className="text-accent underline" onClick={() => mount(false, f)}>
                  {t("Unmount")}
                </button>
              </li>
            ))}
          </ul>
        )}
      </div>
    </div>
  );
}
