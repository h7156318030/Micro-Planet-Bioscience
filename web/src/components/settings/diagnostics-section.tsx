"use client";

import { useEffect, useState } from "react";
import { getDoctor, getHealth, listLogs, readLog, type DoctorCheck, type DoctorReport, type LogFile } from "@/lib/api";
import { buildReport } from "@/lib/diagnostic-report";
import { Card, alertError, btnSecondary } from "@/components/settings/ui";
import { formatBytes } from "@/lib/format-bytes";
import { useI18n } from "@/lib/i18n";
import { PackageInstaller } from "@/components/settings/package-installer";
import { RInstaller } from "@/components/settings/r-installer";
import { PerfCard } from "@/components/settings/perf-card";
import { NotebookResources } from "@/components/settings/notebook-resources";

/** The end of a server log file, for finding out why something failed. Only log files in the data folder can be chosen. */
function LogViewer() {
  const { t } = useI18n();
  const [logs, setLogs] = useState<LogFile[] | null>(null);
  const [name, setName] = useState("");
  const [text, setText] = useState<{ lines: string[]; truncated: boolean } | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    listLogs()
      .then((r) => {
        setLogs(r.logs);
        setName(r.logs[0]?.name ?? "");
      })
      .catch((e) => setError(e instanceof Error ? e.message : String(e)));
  }, []);

  const show = () => {
    if (!name) return;
    setBusy(true);
    setError(null);
    readLog(name, 200)
      .then((r) => setText({ lines: r.lines, truncated: r.truncated }))
      .catch((e) => setError(e instanceof Error ? e.message : String(e)))
      .finally(() => setBusy(false));
  };

  if (logs === null && !error) return <p className="text-sm text-ink-2">{t("Loading…")}</p>;
  if (logs && logs.length === 0) return <p className="text-sm text-ink-2">{t("No log files yet.")}</p>;

  return (
    <div className="space-y-2">
      {error && <div className={alertError}>{error}</div>}
      {logs && logs.length > 0 && (
        <>
          <div className="flex flex-wrap items-center gap-2">
            <label className="text-sm text-ink-2" htmlFor="log-file">
              {t("Log file")}
            </label>
            <select
              id="log-file"
              value={name}
              onChange={(e) => setName(e.target.value)}
              className="rounded-md border border-line bg-paper px-2 py-1 text-sm"
            >
              {logs.map((l) => (
                <option key={l.name} value={l.name}>
                  {l.name} ({formatBytes(l.bytes)})
                </option>
              ))}
            </select>
            <button
              type="button"
              onClick={show}
              disabled={busy || !name}
              className="rounded-md border border-line px-3 py-1 text-sm hover:bg-paper-2 disabled:opacity-50"
            >
              {busy ? t("Loading…") : t("Show the last lines")}
            </button>
          </div>
          {text && (
            <div>
              {text.truncated && <p className="text-xs text-ink-2">{t("Only the end of the file is shown.")}</p>}
              <pre className="max-h-64 overflow-auto rounded-md bg-paper-2 p-2 text-xs whitespace-pre-wrap break-words">
                {text.lines.length ? text.lines.join("\n") : t("The file is empty.")}
              </pre>
            </div>
          )}
        </>
      )}
    </div>
  );
}

const DOT: Record<DoctorCheck["status"], string> = {
  ok: "bg-emerald-500",
  warn: "bg-amber-500",
  fail: "bg-red-500",
};

/** What stops Biomni from working, with the reason and a fix for each problem. Read-only: nothing here changes a setting. */
export function DiagnosticsSection() {
  const { t } = useI18n();
  const [report, setReport] = useState<DoctorReport | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [copied, setCopied] = useState<"ok" | "fail" | null>(null);

  const load = () => {
    setBusy(true);
    setError(null);
    getDoctor()
      .then(setReport)
      .catch((e) => setError(e instanceof Error ? e.message : String(e)))
      .finally(() => setBusy(false));
  };

  useEffect(() => {
    load();
  }, []);

  // U1-4: the text a user pastes into a bug report. Key-like values are redacted before it is copied.
  const copyReport = async () => {
    setCopied(null);
    try {
      const [health, logs] = await Promise.all([getHealth(), listLogs().catch(() => ({ logs: [] as LogFile[] }))]);
      const newest = logs.logs[0];
      const tail = newest ? await readLog(newest.name, 60).catch(() => null) : null;
      const text = buildReport({
        version: health.version ?? "unknown",
        overall: report?.status ?? "unknown",
        checks: report?.checks ?? [],
        logName: newest?.name,
        logLines: tail?.lines,
      });
      await navigator.clipboard.writeText(text);
      setCopied("ok");
    } catch {
      setCopied("fail");
    }
  };

  const headline =
    report?.status === "fail"
      ? t("Something stops Micro-Planet Bioscience from working.")
      : report?.status === "warn"
        ? t("Micro-Planet Bioscience works, with some limits.")
        : report
          ? t("Everything needed is ready.")
          : "";

  return (
    <div className="space-y-4">
      <PerfCard />
      <NotebookResources />
      <Card hint={t("Checks what this computer needs to run Micro-Planet Bioscience. Nothing here changes a setting.")}>
        <div className="space-y-3">
          <div className="flex flex-wrap items-center gap-3">
            <button
              type="button"
              onClick={load}
              disabled={busy}
              className={`${btnSecondary} shrink-0 whitespace-nowrap`}
            >
              {busy ? t("Checking…") : t("Check again")}
            </button>
            <button
              type="button"
              onClick={copyReport}
              className="shrink-0 whitespace-nowrap rounded-md border border-line px-3 py-1.5 text-sm hover:bg-paper-2"
            >
              {copied === "ok" ? t("Copied") : copied === "fail" ? t("Copy failed") : t("Copy the diagnostic report")}
            </button>
            {headline && <span className="text-sm text-ink-2">{headline}</span>}
          </div>

          {error && <div className={alertError}>{error}</div>}

          <LogViewer />

          {report && (
            <ul className="divide-y divide-line">
              {report.checks.filter((c) => c.id !== "pdf").map((c) => (
                <li key={c.id} className="flex gap-3 py-3">
                  <span className={`mt-1.5 h-2.5 w-2.5 shrink-0 rounded-full ${DOT[c.status]}`} aria-hidden />
                  <div className="min-w-0 flex-1">
                    <div className="text-sm font-medium">{t(c.label)}</div>
                    <div className="text-sm text-ink-2 break-words">{t(c.key, c.vars)}</div>
                    {c.status !== "ok" && c.fix && <div className="mt-1 text-sm text-ink break-words">{t(c.fix)}</div>}
                    {c.install.length > 0 && (
                      <div className="mt-2">
                        <PackageInstaller packages={c.install} onDone={load} />
                      </div>
                    )}
                    {c.id === "r" &&
                      c.status !== "ok" &&
                      c.key === "Rscript is not installed, so R packages such as Seurat or DESeq2 are unavailable." && (
                        <div className="mt-2">
                          <RInstaller onDone={load} />
                        </div>
                      )}
                  </div>
                </li>
              ))}
            </ul>
          )}
        </div>
      </Card>
    </div>
  );
}
