"use client";

import { useCallback, useEffect, useState } from "react";
import { getSoftwareStatus, installSoftware, previewSoftware, type ResourceItem, type SoftwarePlan, type SoftwareStatus } from "@/lib/api";
import { useI18n } from "@/lib/i18n";
import { cardBox } from "@/components/settings/ui";
import { StatsLine } from "@/components/library/mount-grid";
import { softwareCounts, softwareRows, type SoftwareFilter } from "@/lib/software";

const KIND = { python: "Python package", r: "R package", cli: "Command-line program", data: "Data file" } as const;

/** The software and data the agent's specialist library names, each marked as on this computer or not, with what can be done about a missing one. Nothing is installed
 *  without a look first (what would be added) and a second press. */
export function SoftwareList({ libraries, data, query, onChanged }: { libraries: ResourceItem[]; data: ResourceItem[]; query: string; onChanged: () => void }) {
  const { t } = useI18n();
  const [filter, setFilter] = useState<SoftwareFilter>("all");
  const [plan, setPlan] = useState<SoftwarePlan | null>(null);
  const [looking, setLooking] = useState("");
  const [problem, setProblem] = useState<{ name: string; text: string } | null>(null);
  const [job, setJob] = useState<SoftwareStatus | null>(null);

  const refresh = useCallback(() => {
    getSoftwareStatus().then(setJob).catch(() => undefined);
  }, []);
  useEffect(() => refresh(), [refresh]);
  const running = Boolean(job?.running);
  useEffect(() => {
    if (!running) return;
    const timer = setInterval(() => {
      getSoftwareStatus()
        .then((next) => {
          setJob(next);
          if (!next.running) onChanged();
        })
        .catch(() => undefined);
    }, 2000);
    return () => clearInterval(timer);
  }, [running, onChanged]);

  const said = (name: string) => (e: unknown) => setProblem({ name, text: e instanceof Error ? e.message : String(e) });
  const look = (name: string) => {
    setLooking(name);
    setPlan(null);
    setProblem(null);
    previewSoftware(name)
      .then(setPlan)
      .catch(said(name))
      .finally(() => setLooking(""));
  };
  const confirm = (name: string) => {
    setProblem(null);
    installSoftware(name)
      .then((s) => {
        setJob(s);
        setPlan(null);
      })
      .catch(said(name));
  };

  const all = [...libraries, ...data.filter((d) => d.installed === false)];
  const counts = softwareCounts(all);
  const shown = softwareRows(all, filter, query);
  const chip = (id: SoftwareFilter, label: string, n: number) => (
    <button
      key={id}
      type="button"
      aria-pressed={filter === id}
      onClick={() => setFilter(id)}
      className={`rounded-full border px-3 py-0.5 text-xs ${filter === id ? "border-accent bg-accent-soft text-accent" : "border-line text-soft hover:border-accent"}`}
    >
      {label} {n}
    </button>
  );

  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center gap-2">
        {chip("all", t("All"), counts.all)}
        {chip("installed", t("Installed"), counts.installed)}
        {chip("missing", t("Not installed"), counts.missing)}
        <span className="text-xs text-soft">{t("Checked on this computer. The data files shown here are the ones not downloaded yet.")}</span>
      </div>
      {job && job.name && (job.running || job.ok !== null) && (
        <div className={`${cardBox} text-sm`} role="status">
          <p className={job.ok === false ? "text-warn" : ""}>
            {job.running ? t("Installing {name}…", { name: job.name }) : job.ok ? t("{name} is installed.", { name: job.name }) : t("{name} could not be installed.", { name: job.name })}
          </p>
          {(job.running || job.ok === false) && job.log.length > 0 && <pre className="mt-2 max-h-32 overflow-auto whitespace-pre-wrap rounded-md bg-codebg p-2 font-mono text-xs">{job.log.slice(-8).join("\n")}</pre>}
        </div>
      )}
      <ul className="grid gap-3 sm:grid-cols-2">
        {shown.map((i) => (
          <li key={i.name} className={cardBox}>
            <p className="flex items-center gap-2">
              <span className="min-w-0 break-all font-mono text-sm font-medium">{i.name}</span>
              {i.installed !== undefined && (
                <span className={`ml-auto shrink-0 rounded px-1.5 py-0.5 text-xs ${i.installed ? "bg-accent-soft text-accent" : "bg-codebg text-warn"}`}>
                  {i.installed ? t("Installed") : t("Not installed")}
                </span>
              )}
            </p>
            <p className="mt-1 line-clamp-3 text-xs text-soft">{i.description || t("(no description)")}</p>
            {i.installed !== false && (
              <p className="mt-1 text-[11px] text-soft">
                <StatsLine stats={i.stats} />
              </p>
            )}
            {i.installed === false && (
              <div className="mt-2 space-y-1 text-xs">
                <p className="text-soft">{i.kind ? t(KIND[i.kind]) : ""}</p>
                {(i.method === "pip" || i.method === "r" || i.method === "download") && plan?.name !== i.name && (
                  <button type="button" onClick={() => look(i.name)} disabled={running || Boolean(looking)} className="rounded-md border border-line px-2 py-0.5 hover:border-accent disabled:opacity-50">
                    {looking === i.name ? t("Checking…") : i.method === "download" ? t("Download…") : t("Install…")}
                  </button>
                )}
                {plan?.name === i.name && (
                  <div className="rounded-md border border-line p-2">
                    {plan.ok ? (
                      <>
                        <p>
                          {t("This will add: {list}", { list: plan.adds.join(", ") })}
                          {plan.size_bytes > 0 && ` (${(plan.size_bytes / 1e9).toFixed(2)} GB)`}
                        </p>
                        <div className="mt-1.5 flex gap-2">
                          <button type="button" onClick={() => confirm(i.name)} disabled={running} className="rounded-md bg-accent px-2 py-0.5 text-white disabled:opacity-50">
                            {t("Confirm install")}
                          </button>
                          <button type="button" onClick={() => setPlan(null)} className="rounded-md px-2 py-0.5 text-soft hover:text-ink">
                            {t("Cancel")}
                          </button>
                        </div>
                      </>
                    ) : (
                      <>
                        <p className="text-warn">{plan.why}</p>
                        {plan.changes.length > 0 && <p className="mt-1 text-soft">{plan.changes.join(", ")}</p>}
                        <button type="button" onClick={() => setPlan(null)} className="mt-1 text-soft hover:text-ink">
                          {t("Close")}
                        </button>
                      </>
                    )}
                  </div>
                )}
                {i.method === "link" && (
                  <p>
                    <a href={i.url} target="_blank" rel="noreferrer" className="text-accent underline-offset-2 hover:underline">
                      {t("Official download page")} ↗
                    </a>
                    <span className="ml-2 text-soft">
                      {i.platform === "windows" ? t("Has a Windows version.") : i.platform === "linux" ? t("Linux or macOS only (on Windows, inside WSL).") : t("See the page for Windows support.")}
                    </span>
                  </p>
                )}
                {!i.method && <p className="text-soft">{i.platform === "linux" ? t("No version for Windows (it runs on Linux, for example inside WSL).") : t("It cannot be installed from here.")}</p>}
                {problem?.name === i.name && <p className="text-warn">{problem.text}</p>}
              </div>
            )}
          </li>
        ))}
      </ul>
      {shown.length === 0 && <p className="mt-10 text-center text-sm text-soft">{t("No matching items.")}</p>}
    </div>
  );
}
