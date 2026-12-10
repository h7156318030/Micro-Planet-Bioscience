"use client";

import { useEffect, useState } from "react";
import { getPipelineEnv, getPipelineSetup, runPipelineSetup, setPipelineProfile, type PipelineAction, type PipelineEnv } from "@/lib/api";
import { cardBox } from "@/components/settings/ui";
import { useI18n } from "@/lib/i18n";

const NL = String.fromCharCode(10);

/** Can a Nextflow pipeline run here? What is missing, what to do next, and how the pipeline gets its tools (Docker is one choice, not a requirement). */
export function PipelineEnvCard({ onProfile }: { onProfile?: (p: string) => void }) {
  const { t } = useI18n();
  const [env, setEnv] = useState<PipelineEnv | null>(null);
  const [error, setError] = useState("");
  const [checking, setChecking] = useState(false);
  const [jobs, setJobs] = useState<Record<string, { state: string; log: string[] }>>({});
  const [folder, setFolder] = useState("");
  const running = Object.values(jobs).some((j) => j.state === "running");
  useEffect(() => {
    if (!running) return;
    const timer = setInterval(() => {
      getPipelineSetup()
        .then((j) => {
          setJobs(j);
          if (!Object.values(j).some((x) => x.state === "running")) read();
        })
        .catch(() => undefined);
    }, 3000);
    return () => clearInterval(timer);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [running]);
  const run = (a: PipelineAction) => {
    const shown = [t(a.title), "", t(a.what), "", ...a.commands, "", t("Download about {n} MB. Run these commands now?", { n: a.download_mb })].join(NL);
    if (!window.confirm(shown)) return;
    if (a.needs_second_confirm && !window.confirm(t("This changes WSL itself. Are you sure?"))) return;
    runPipelineSetup(a.id, { confirm: true, second_confirm: a.needs_second_confirm, folder: a.id === "wsl-fresh" ? folder.trim() : "" })
      .then((j) => setJobs((cur) => ({ ...cur, [a.id]: { state: j.state, log: j.log } })))
      .catch((e) => setError(e instanceof Error ? e.message : String(e)));
  };
  const read = () => {
    setChecking(true);
    getPipelineEnv()
      .then((e) => {
        setEnv(e);
        setJobs((cur) => ({ ...e.setup_jobs, ...Object.fromEntries(Object.entries(cur).filter(([, v]) => v.state === "running")) }));
        setFolder((f) => f || e.default_folder);
        onProfile?.(e.profile);
        setError("");
      })
      .catch((e) => setError(e instanceof Error ? e.message : String(e)))
      .finally(() => setChecking(false));
  };
  useEffect(() => {
    const timer = setTimeout(read, 0);
    return () => clearTimeout(timer);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const mark = (ok: boolean) => <span className={ok ? "text-accent" : "text-warn"}>{ok ? "✓" : "✗"}</span>;
  const tools = env?.wsl.tools ?? {};
  return (
    <section className={`${cardBox} mt-4 space-y-3 text-sm`} aria-label={t("Pipeline environment")}>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 className="font-serif text-lg font-semibold">{t("Can pipelines run here?")}</h2>
        <button type="button" onClick={read} disabled={checking} className="rounded-md border border-line px-2.5 py-1 text-xs hover:border-accent disabled:opacity-50">
          {checking ? t("Checking…") : t("Check again")}
        </button>
      </div>
      {error && <p className="text-warn">{error}</p>}
      {env && (
        <>
          <p className={env.runnable ? "text-accent" : "text-warn"}>{t(env.next)}</p>
          <ul className="space-y-1 text-xs">
            {env.platform === "windows" && (
              <>
                <li>
                  {mark(env.wsl.installed)} WSL2 {env.wsl.default && <span className="text-soft">· {env.wsl.default}</span>}
                </li>
                <li>
                  {mark(env.wsl.usable)} {t("A Linux distribution that starts")}
                  {env.wsl.problem && <span className="block break-words text-soft">{env.wsl.problem}</span>}
                </li>
                <li>
                  {mark(!!tools.java)} {t("Java 17 or newer, inside WSL")}
                  {env.windows_java && <span className="text-soft"> · {t("on Windows")}: {env.windows_java}</span>}
                </li>
                <li>
                  {mark(!!tools.nextflow)} Nextflow {t("inside WSL")} <span className="text-soft">({t("about 20 MB")})</span>
                </li>
                {env.c_drive_free_gb !== null && env.c_drive_free_gb < 5 && (
                  <li className="text-warn">{t("The C drive has only {n} GB free: WSL and the pipelines' tools should live on another drive.", { n: env.c_drive_free_gb })}</li>
                )}
              </>
            )}
          </ul>
          {env.actions.length > 0 && (
            <div className="space-y-2">
              <p className="text-xs font-medium text-soft">{t("What is missing, and a button for each")}</p>
              {env.actions.map((a) => {
                const job = jobs[a.id];
                return (
                  <div key={a.id} className="space-y-1.5 rounded-lg border border-line p-2.5 text-xs">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <span className="text-sm font-medium">{t(a.title)}</span>
                      <button type="button" disabled={!a.available || job?.state === "running"} onClick={() => run(a)} className="rounded-md border border-line px-2.5 py-1 hover:border-accent disabled:opacity-50">
                        {job?.state === "running" ? t("Running…") : t("Install")}
                      </button>
                    </div>
                    <p className="text-soft">{t(a.what)}</p>
                    <pre className="overflow-x-auto rounded bg-codebg p-1.5 text-[11px]">{a.commands.join(NL)}</pre>
                    <p className="text-soft">{t("Download about {n} MB", { n: a.download_mb })}{!a.available && ` · ${t("Do the step before it first (see the order on the page).")}`}</p>
                    {a.id === "wsl-fresh" && (
                      <label className="block">
                        <span className="text-soft">{t("Folder for the new Linux distribution")}</span>
                        <input value={folder} onChange={(e) => setFolder(e.target.value)} className="mt-0.5 w-full rounded-md border border-line bg-card px-2 py-1 font-mono" />
                      </label>
                    )}
                    {job && job.state !== "idle" && (
                      <pre className={`max-h-40 overflow-auto rounded bg-codebg p-1.5 text-[11px] ${job.state === "failed" ? "text-warn" : ""}`}>{job.log.join(NL) || "…"}</pre>
                    )}
                  </div>
                );
              })}
            </div>
          )}
          <div>
            <p className="mb-1 text-xs font-medium text-soft">{t("How a pipeline gets its tools (Docker is not required)")}</p>
            <div role="radiogroup" aria-label={t("Tools of a pipeline")} className="grid gap-2 sm:grid-cols-2">
              {env.profiles.map((p) => (
                <button
                  key={p.id}
                  type="button"
                  role="radio"
                  aria-checked={env.profile === p.id}
                  onClick={() =>
                    setPipelineProfile(p.id)
                      .then(() => {
                        setEnv({ ...env, profile: p.id });
                        onProfile?.(p.id);
                      })
                      .catch((e) => setError(e instanceof Error ? e.message : String(e)))
                  }
                  className={`rounded-lg border p-2.5 text-left text-xs ${env.profile === p.id ? "border-accent bg-accent-soft" : "border-line hover:border-accent"}`}
                >
                  <span className="flex items-center justify-between gap-2">
                    <span className="text-sm font-medium">{t(p.label)}</span>
                    <span className={p.available ? "text-accent" : "text-soft"}>{p.available ? t("found") : t("not found")}</span>
                  </span>
                  <span className="mt-1 block text-soft">{t(p.needs)}</span>
                </button>
              ))}
            </div>
          </div>
        </>
      )}
    </section>
  );
}
