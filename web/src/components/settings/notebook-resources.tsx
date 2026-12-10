"use client";

import { useCallback, useEffect, useState } from "react";
import { getComputeNotebooks, stopKernel, type ComputeNotebooks } from "@/lib/api";
import { Card, alertError } from "@/components/settings/ui";
import { useI18n } from "@/lib/i18n";

const gb = (n: number) => `${(n / 1024 ** 3).toFixed(1)} GB`;
const mb = (n: number) => (n >= 1024 ** 3 ? gb(n) : `${Math.round(n / 1024 ** 2)} MB`);

/**
 * Notebook resources and the computer's load, the way a research workbench shows them. A notebook is the persistent Python or R session a conversation keeps: variables and
 * loaded packages stay alive between steps, so a later step can use what an earlier one computed. Each running session is a kernel, a separate process that holds the data in memory;
 * it is ended after a while idle, and can be stopped here to free the memory (the conversation's next code step starts a fresh one).
 */
export function NotebookResources({ projectId = "" }: { projectId?: string }) {
  const { t } = useI18n();
  const [data, setData] = useState<ComputeNotebooks | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [scope, setScope] = useState<"all" | "project">("all");
  const [details, setDetails] = useState(false);
  const [busy, setBusy] = useState(false);

  const load = useCallback(() => {
    setBusy(true);
    getComputeNotebooks(projectId)
      .then((d) => {
        setData(d);
        setError(null);
      })
      .catch((e) => setError(e instanceof Error ? e.message : String(e)))
      .finally(() => setBusy(false));
  }, [projectId]);

  useEffect(() => {
    const first = setTimeout(load, 0);
    const timer = setInterval(load, 10000);
    return () => {
      clearTimeout(first);
      clearInterval(timer);
    };
  }, [load]);

  const stop = async (pid: number) => {
    if (!window.confirm(t("Stop this kernel? Its variables are lost; the conversation's next code step starts a fresh one."))) return;
    await stopKernel(pid).catch((e) => setError(e instanceof Error ? e.message : String(e)));
    load();
  };

  const kernels = (data?.kernels ?? []).filter((k) => scope === "all" || !projectId || k.project_id === projectId);
  const totalMemory = kernels.reduce((n, k) => n + k.memory, 0);
  const totalCores = kernels.reduce((n, k) => n + k.cores, 0);
  const m = data?.machine;
  const refresh = (
    <button type="button" onClick={load} disabled={busy} title={t("Refresh")} aria-label={t("Refresh")} className="rounded-md border border-line px-2 py-1 text-sm text-soft hover:border-accent disabled:opacity-50">
      ↻
    </button>
  );

  return (
    <div className="space-y-4">
      {error && <div className={alertError}>{error}</div>}

      <Card title={t("Notebook resources")} hint={t("A notebook is the Python or R session a conversation keeps: its variables and loaded packages stay alive between steps.")}>
        <div className="flex items-center justify-between gap-3">
          <p className="text-sm text-soft">{t("{n} sessions with a notebook running", { n: data?.project_sessions ?? 0 })}</p>
          {refresh}
        </div>
        {data && data.kernels.length === 0 && <p className="mt-3 text-center text-sm text-soft">{t("No notebook is running.")}</p>}
      </Card>

      <Card title={t("This computer")} hint={m ? `${m.name} · ${m.system}` : undefined}>
        {m ? (
          <>
            <dl className="grid gap-x-8 gap-y-1 text-sm sm:grid-cols-2">
              <div className="flex justify-between gap-3">
                <dt className="text-soft">{t("Processor use")}</dt>
                <dd className="tabular-nums">{m.cpu_percent.toFixed(1)}%</dd>
              </div>
              <div className="flex justify-between gap-3">
                <dt className="text-soft">{t("Memory in use")}</dt>
                <dd className="tabular-nums">
                  {gb(m.memory_used)} / {gb(m.memory_total)}
                </dd>
              </div>
              {m.commit_used !== null && m.commit_limit !== null && (
                <div className="flex justify-between gap-3">
                  <dt className="text-soft" title={t("What the system has promised to programs, against what it can promise (memory and the paging file)")}>
                    {t("Committed memory / limit")}
                  </dt>
                  <dd className="tabular-nums">
                    {gb(m.commit_used)} / {gb(m.commit_limit)}
                  </dd>
                </div>
              )}
            </dl>
            <button type="button" onClick={() => setDetails((v) => !v)} aria-expanded={details} className="mt-2 text-xs text-soft hover:text-ink">
              {details ? "▾" : "▸"} {t("System details")}
            </button>
            {details && (
              <p className="mt-1 text-xs text-soft">
                {t("{n} logical processors", { n: m.cpus })} · {m.system}
                {data?.r_installed ? ` · ${t("R is installed")}` : ` · ${t("R is not installed")}`}
              </p>
            )}
          </>
        ) : (
          <p className="text-sm text-soft">{t("Loading…")}</p>
        )}
      </Card>

      <Card title={t("Kernels")}>
        <p className="text-sm text-soft">
          {t("{n} kernels", { n: kernels.length })} · {mb(totalMemory)} · {t("{n} cores", { n: totalCores.toFixed(2) })}
        </p>
        <div role="radiogroup" aria-label={t("Which kernels")} className="mt-2 flex w-fit overflow-hidden rounded-md border border-line text-xs">
          {([["all", t("All kernels")], ["project", t("This project")]] as const).map(([id, label]) => (
            <button
              key={id}
              type="button"
              role="radio"
              aria-checked={scope === id}
              onClick={() => setScope(id)}
              className={`px-2.5 py-1 ${scope === id ? "bg-accent text-white dark:text-black" : "bg-card text-soft hover:text-ink"}`}
            >
              {label}
            </button>
          ))}
        </div>
        {kernels.length === 0 ? (
          <p className="mt-4 text-center text-sm text-soft">{t("No notebook process is being tracked.")}</p>
        ) : (
          <ul className="mt-3 divide-y divide-line">
            {kernels.map((k) => (
              <li key={k.pid} className="flex flex-wrap items-center gap-3 py-2 text-sm">
                <span className="rounded bg-codebg px-1.5 py-px text-xs uppercase">{k.language === "r" ? "R" : "Python"}</span>
                <span className="min-w-0 flex-1 truncate" title={k.cwd}>
                  {k.title || k.session || `pid ${k.pid}`}
                </span>
                <span className="tabular-nums text-xs text-soft">
                  {mb(k.memory)} · {k.cpu_percent.toFixed(1)}% · {new Date(k.started * 1000).toLocaleTimeString()}
                </span>
                <button type="button" onClick={() => stop(k.pid)} className="rounded-md px-2 py-1 text-xs text-soft hover:text-warn">
                  {t("Stop")}
                </button>
              </li>
            ))}
          </ul>
        )}
      </Card>
    </div>
  );
}
