"use client";

import { useEffect, useState } from "react";
import { getEvalBenchRuns, getEvalBenchSuite, runEvalBench, type EvalBenchItem, type EvalBenchRun } from "@/lib/api";
import { Card } from "@/components/settings/ui";
import { useI18n } from "@/lib/i18n";

/** Built-in Biomedical Benchmark (EvalBench Lite) for comparing accuracy, hallucination safety, and latency across models. */
export function EvalBenchCard() {
  const { t } = useI18n();
  const [suite, setSuite] = useState<EvalBenchItem[]>([]);
  const [runs, setRuns] = useState<EvalBenchRun[]>([]);
  const [running, setRunning] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const [expanded, setExpanded] = useState<string | null>(null);

  useEffect(() => {
    getEvalBenchSuite().then((r) => setSuite(r.suite)).catch(() => {});
    getEvalBenchRuns().then((r) => setRuns(r.runs)).catch(() => {});
  }, []);

  const startRun = async () => {
    setRunning(true);
    setErr(null);
    try {
      const rec = await runEvalBench();
      setRuns((prev) => [rec, ...prev]);
      setExpanded(rec.run_id);
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e));
    } finally {
      setRunning(false);
    }
  };

  return (
    <div className="space-y-4">
      <Card
        title={t("Biomedical Model Benchmark (EvalBench Lite)")}
        hint={t("Run a curated 6-item biomedical & anti-hallucination suite on your active model to compare accuracy, fabricated-PMID refusal, and latency side-by-side.")}
      >
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex flex-wrap gap-1.5">
            {suite.map((item) => (
              <span key={item.id} className="rounded-full border border-line bg-paper px-2.5 py-0.5 text-xs text-soft">
                {t(item.category)}
              </span>
            ))}
          </div>
          <button
            type="button"
            disabled={running}
            onClick={() => void startRun()}
            className="rounded-lg bg-accent px-3.5 py-1.5 text-xs font-medium text-white dark:text-black disabled:opacity-50"
          >
            {running ? t("Running benchmark…") : t("Run benchmark on active model")}
          </button>
        </div>
        {err && <p className="mt-2 text-xs text-warn">{err}</p>}
      </Card>

      {runs.length > 0 && (
        <Card title={t("Model comparison history")}>
          <div className="overflow-x-auto">
            <table className="w-full border-collapse text-left text-xs">
              <thead>
                <tr className="border-b border-line text-soft">
                  <th className="p-2 font-medium">{t("Model")}</th>
                  <th className="p-2 font-medium">{t("Accuracy")}</th>
                  <th className="p-2 font-medium">{t("Hallucination safety")}</th>
                  <th className="p-2 font-medium">{t("Avg latency")}</th>
                  <th className="p-2 font-medium">{t("Date")}</th>
                  <th className="p-2" />
                </tr>
              </thead>
              <tbody className="divide-y divide-line">
                {runs.map((r) => (
                  <tr key={r.run_id}>
                    <td className="p-2 font-medium">{r.model}</td>
                    <td className="p-2 font-mono">{r.passed}/{r.total} ({r.accuracy_pct}%)</td>
                    <td className="p-2 font-mono">{r.hallucination_safe_pct}%</td>
                    <td className="p-2 font-mono">{(r.avg_latency_ms / 1000).toFixed(1)}s</td>
                    <td className="p-2 text-soft">{r.timestamp.slice(0, 16).replace("T", " ")}</td>
                    <td className="p-2 text-right">
                      <button
                        type="button"
                        onClick={() => setExpanded(expanded === r.run_id ? null : r.run_id)}
                        className="text-accent hover:underline"
                      >
                        {expanded === r.run_id ? t("Hide") : t("Details")}
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          {expanded && runs.find((x) => x.run_id === expanded) && (
            <ul className="mt-3 space-y-2 border-t border-line pt-3 text-xs">
              {runs
                .find((x) => x.run_id === expanded)!
                .results.map((item) => (
                  <li key={item.id} className="rounded-lg border border-line bg-paper p-2.5">
                    <div className="flex items-center justify-between gap-2">
                      <span className="font-medium">
                        {item.passed ? "✓" : "✕"} [{t(item.category)}] {t(item.title)}
                      </span>
                      <span className="font-mono text-soft">{(item.latency_ms / 1000).toFixed(1)}s</span>
                    </div>
                    {item.error ? (
                      <p className="mt-1 text-warn">{item.error}</p>
                    ) : (
                      <p className="mt-1 line-clamp-2 text-soft">{item.excerpt}</p>
                    )}
                  </li>
                ))}
            </ul>
          )}
        </Card>
      )}
    </div>
  );
}
