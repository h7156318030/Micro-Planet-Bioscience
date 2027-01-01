"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import {
  getSoftwareStatus,
  installSoftware,
  installSoftwareBatch,
  previewSoftware,
  type ResourceItem,
  type SoftwarePlan,
  type SoftwareStatus,
} from "@/lib/api";
import { useI18n } from "@/lib/i18n";
import { cardBox } from "@/components/settings/ui";
import { StatsLine } from "@/components/library/mount-grid";
import { softwareCounts, softwareRows, type SoftwareFilter } from "@/lib/software";

const KIND = { python: "Python package", r: "R package", cli: "Command-line program", data: "Data file" } as const;
const MIRRORS = [
  { id: "official", label: "Official PyPI (pypi.org)" },
  { id: "tuna", label: "Tsinghua Mirror (China, fast)" },
  { id: "aliyun", label: "Aliyun Mirror (China, fast)" },
] as const;

function isInstallable(i: ResourceItem): boolean {
  return i.installed === false && (i.method === "pip" || i.method === "r" || i.method === "download");
}

/** Software & data packages: supports one-click install, multi-select batch install with PyPI mirror selection, and optional dry-run preview. */
export function SoftwareList({ libraries, data, query, onChanged }: { libraries: ResourceItem[]; data: ResourceItem[]; query: string; onChanged: () => void }) {
  const { t } = useI18n();
  const [filter, setFilter] = useState<SoftwareFilter>("all");
  const [mirror, setMirror] = useState<string>("tuna");
  const [selected, setSelected] = useState<string[]>([]);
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
          if (!next.running) {
            onChanged();
            setSelected((prev) => prev.filter((n) => !(next.batch?.succeeded ?? []).includes(n)));
          }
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

  const quickInstall = (names: string[]) => {
    if (!names.length) return;
    setProblem(null);
    setPlan(null);
    installSoftwareBatch(names, mirror)
      .then((s) => setJob(s))
      .catch(said(names[0]));
  };

  const all = useMemo(() => [...libraries, ...data.filter((d) => d.installed === false)], [libraries, data]);
  const counts = softwareCounts(all);
  const shown = softwareRows(all, filter, query);
  const installableVisible = useMemo(() => shown.filter(isInstallable).map((i) => i.name), [shown]);
  const selectedSet = useMemo(() => new Set(selected), [selected]);

  const toggleSelect = (name: string) => {
    setSelected((prev) => {
      if (prev.includes(name)) return prev.filter((x) => x !== name);
      if (prev.length >= 30) return prev;
      return [...prev, name];
    });
  };

  const selectVisible = () => {
    setSelected(installableVisible.slice(0, 30));
  };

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

  const batch = job?.batch ?? null;
  const pct = batch && batch.total > 0 ? Math.round((batch.done / batch.total) * 100) : 0;

  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center gap-2">
        {chip("all", t("All"), counts.all)}
        {chip("installed", t("Installed"), counts.installed)}
        {chip("missing", t("Not installed"), counts.missing)}
        <span className="text-xs text-soft">{t("Checked on this computer. Select missing Python or R packages to install via official PyPI or a fast China mirror.")}</span>
      </div>

      {/* Multi-select batch install toolbar */}
      {counts.missing > 0 && (
        <div className="flex flex-wrap items-center gap-2 rounded-xl border border-line bg-paper-2/60 px-3 py-2 text-xs">
          <label className="flex items-center gap-1.5 text-soft">
            <span>{t("Download mirror")}</span>
            <select
              value={mirror}
              onChange={(e) => setMirror(e.target.value)}
              disabled={running}
              className="rounded-md border border-line bg-paper px-2 py-1 text-xs text-ink"
            >
              {MIRRORS.map((m) => (
                <option key={m.id} value={m.id}>
                  {t(m.label)}
                </option>
              ))}
            </select>
          </label>
          <button
            type="button"
            disabled={running || installableVisible.length === 0}
            onClick={selectVisible}
            className="rounded-md border border-line bg-card px-2.5 py-1 hover:border-accent disabled:opacity-40"
          >
            {t("Select visible ({n})", { n: Math.min(installableVisible.length, 30) })}
          </button>
          {selected.length > 0 && (
            <button
              type="button"
              disabled={running}
              onClick={() => setSelected([])}
              className="rounded-md border border-line px-2 py-1 text-soft hover:text-ink disabled:opacity-40"
            >
              {t("Clear selection")}
            </button>
          )}
          <button
            type="button"
            disabled={running || selected.length === 0}
            onClick={() => quickInstall(selected)}
            className="ml-auto rounded-md bg-accent px-3 py-1 font-medium text-white disabled:opacity-40 dark:text-black"
          >
            {running ? t("Installing…") : t("Batch install ({n})", { n: selected.length })}
          </button>
        </div>
      )}

      {/* Live single / batch progress card */}
      {job && job.name && (job.running || job.ok !== null) && (
        <div className={`${cardBox} space-y-2 text-sm`} role="status">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <p className={job.ok === false ? "font-medium text-warn" : "font-medium"}>
              {job.running
                ? t("Installing {name}…", { name: job.name })
                : job.ok
                  ? t("Install complete: {name}", { name: job.name })
                  : t("Finished with errors: {name}", { name: job.name })}
            </p>
            {batch && (
              <span className="text-xs text-soft tabular-nums">
                {batch.done} / {batch.total} ({pct}%)
              </span>
            )}
          </div>
          {batch && batch.total > 1 && (
            <div className="h-1.5 w-full overflow-hidden rounded-full bg-paper-2">
              <div className="h-full rounded-full bg-accent transition-all" style={{ width: `${pct}%` }} />
            </div>
          )}
          {batch && (batch.succeeded.length > 0 || batch.failed.length > 0) && (
            <div className="flex flex-wrap gap-2 text-xs">
              {batch.succeeded.length > 0 && (
                <span className="rounded-full bg-emerald-500/15 px-2 py-0.5 text-emerald-700 dark:text-emerald-300">
                  ✓ {t("{n} installed", { n: batch.succeeded.length })}: {batch.succeeded.join(", ")}
                </span>
              )}
              {batch.failed.length > 0 && (
                <span className="rounded-full bg-red-500/15 px-2 py-0.5 text-red-700 dark:text-red-300">
                  ✗ {t("{n} failed", { n: batch.failed.length })}: {batch.failed.map((f) => f.name).join(", ")}
                </span>
              )}
            </div>
          )}
          {(job.running || job.ok === false) && job.log.length > 0 && (
            <pre className="max-h-36 overflow-auto whitespace-pre-wrap rounded-md bg-codebg p-2 font-mono text-xs">{job.log.slice(-10).join("\n")}</pre>
          )}
        </div>
      )}

      <ul className="grid gap-3 sm:grid-cols-2">
        {shown.map((i) => {
          const canInstall = isInstallable(i);
          const checked = selectedSet.has(i.name);
          return (
            <li key={i.name} className={`${cardBox} ${checked ? "border-accent bg-accent-soft/20" : ""}`}>
              <p className="flex items-center gap-2">
                {canInstall && (
                  <input
                    type="checkbox"
                    checked={checked}
                    disabled={running}
                    onChange={() => toggleSelect(i.name)}
                    aria-label={t("Select {name}", { name: i.name })}
                    className="h-4 w-4 shrink-0 cursor-pointer accent-accent"
                  />
                )}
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
                <div className="mt-2 space-y-1.5 text-xs">
                  <p className="text-soft">{i.kind ? t(KIND[i.kind]) : ""}</p>
                  {canInstall && plan?.name !== i.name && (
                    <div className="flex flex-wrap items-center gap-1.5">
                      <button
                        type="button"
                        onClick={() => quickInstall([i.name])}
                        disabled={running || Boolean(looking)}
                        className="rounded-md bg-accent px-2.5 py-0.5 font-medium text-white disabled:opacity-50 dark:text-black"
                      >
                        {i.method === "download" ? t("One-click download") : t("One-click install")}
                      </button>
                      <button
                        type="button"
                        onClick={() => look(i.name)}
                        disabled={running || Boolean(looking)}
                        className="rounded-md border border-line px-2 py-0.5 text-soft hover:border-accent hover:text-ink disabled:opacity-50"
                      >
                        {looking === i.name ? t("Checking…") : t("Preview")}
                      </button>
                    </div>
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
          );
        })}
      </ul>
    </div>
  );
}
