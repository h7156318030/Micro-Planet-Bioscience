"use client";

import { useEffect, useState } from "react";
import { compareEvalRuns, listEvalRuns, type EvalComparison, type EvalRun } from "@/lib/api";
import { Card, alertError, inputCls } from "@/components/settings/ui";
import { defaultPair, differentSize, formatDelta, formatMetric, metricLabel, tone, worseMetrics } from "@/lib/eval-runs";
import { useI18n } from "@/lib/i18n";

/** Saved evaluation runs set side by side, so a change that made the agent worse shows up. Nothing here starts a model call: a run is made
 *  with the evalbench command (python -m biomni_ui.tools.evalbench run <label>) and listed here when it is saved. */
export function QualityCard() {
  const { t } = useI18n();
  const [runs, setRuns] = useState<EvalRun[] | null>(null);
  const [before, setBefore] = useState("");
  const [after, setAfter] = useState("");
  const [result, setResult] = useState<EvalComparison | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    listEvalRuns()
      .then((r) => {
        setRuns(r.runs);
        const pair = defaultPair(r.runs);
        if (pair) {
          setBefore(pair.before);
          setAfter(pair.after);
        }
      })
      .catch((e) => setError(e instanceof Error ? e.message : String(e)));
  }, []);

  useEffect(() => {
    if (!before || !after) return;
    let current = true;
    compareEvalRuns(before, after)
      .then((r) => {
        if (current) {
          setResult(r);
          setError(null);
        }
      })
      .catch((e) => {
        if (current) {
          setResult(null);
          setError(e instanceof Error ? e.message : String(e));
        }
      });
    return () => {
      current = false;
    };
  }, [before, after]);

  const toneCls = { warn: "text-warn", good: "text-accent", plain: "text-soft" } as const;
  const verdictText = { worse: t("Worse"), better: t("Better"), same: t("Same") } as const;
  const option = (r: EvalRun) => (
    <option key={r.name} value={r.name}>
      {r.name} · {new Date(r.saved_at * 1000).toLocaleDateString()}
    </option>
  );

  return (
    <Card
      hint={t("Saved evaluation runs set side by side. A fall in facts found, tools used or sources cited, or a rise in unsupported identifiers, is listed as a regression. Times are not judged.")}
    >
      {error && <div className={alertError}>{error}</div>}
      {!runs && !error && <p className="text-sm text-ink-2">{t("Loading…")}</p>}
      {runs && runs.length === 0 && <p className="text-sm text-soft">{t("No evaluation run has been saved yet.")}</p>}
      {runs && runs.length === 1 && <p className="text-sm text-soft">{t("Only one run is saved. Two runs are needed to compare.")}</p>}
      {runs && runs.length >= 2 && (
        <>
          <div className="grid gap-3 sm:grid-cols-2">
            <label className="space-y-1 text-sm">
              <span className="text-xs text-soft">{t("Earlier run")}</span>
              <select value={before} onChange={(e) => setBefore(e.target.value)} className={inputCls}>
                {runs.map(option)}
              </select>
            </label>
            <label className="space-y-1 text-sm">
              <span className="text-xs text-soft">{t("Later run")}</span>
              <select value={after} onChange={(e) => setAfter(e.target.value)} className={inputCls}>
                {runs.map(option)}
              </select>
            </label>
          </div>
          {differentSize(runs, before, after) && (
            <p className="text-xs text-warn">{t("These two runs asked different numbers of questions, so the totals are not comparable one to one.")}</p>
          )}
          {result && (
            <>
              <p role="status" className={`text-sm font-medium ${result.regressions.length ? "text-warn" : ""}`}>
                {result.regressions.length ? t("{n} regressions found.", { n: result.regressions.length }) : t("No regression.")}
                {worseMetrics(result.metrics).length === 0 && result.regressions.length > 0 && ` ${t("The numbers held, but some questions got worse.")}`}
              </p>
              <div className="overflow-x-auto">
                <table className="w-full text-left text-sm">
                  <thead>
                    <tr className="text-xs text-soft">
                      <th className="py-1 pr-3 font-normal">{t("Measure")}</th>
                      <th className="py-1 pr-3 font-normal">{t("Earlier")}</th>
                      <th className="py-1 pr-3 font-normal">{t("Later")}</th>
                      <th className="py-1 font-normal">{t("Change")}</th>
                    </tr>
                  </thead>
                  <tbody>
                    {result.metrics.map((m) => (
                      <tr key={m.metric} className="border-t border-line">
                        <td className="py-1 pr-3">{t(metricLabel(m.metric))}</td>
                        <td className="py-1 pr-3">{formatMetric(m.metric, m.before)}</td>
                        <td className="py-1 pr-3">{formatMetric(m.metric, m.after)}</td>
                        <td className={`py-1 ${toneCls[tone(m.verdict)]}`}>
                          {verdictText[m.verdict]} ({formatDelta(m.metric, m.delta)})
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              {result.questions.length > 0 && (
                <div className="space-y-1">
                  <p className="text-xs text-soft">{t("Questions that got worse")}</p>
                  <ul className="list-disc space-y-1 pl-5 text-sm">
                    {result.questions.map((q) => (
                      <li key={q.id}>
                        <span className="font-medium">{q.id}</span>
                        {q.category && <span className="text-soft"> ({q.category})</span>}: {q.notes.join("; ")}
                      </li>
                    ))}
                  </ul>
                </div>
              )}
              {result.missing_in_after.length > 0 && (
                <p className="text-xs text-soft">{t("Not run in the later run: {ids}", { ids: result.missing_in_after.join(", ") })}</p>
              )}
            </>
          )}
        </>
      )}
    </Card>
  );
}
