"use client";

import { useEffect, useState } from "react";
import { autoSetupKilo, getKiloBest, type KiloAutoSetupResult, type KiloBestReport } from "@/lib/api";
import { modelsChanged } from "@/lib/models-bus";
import { Card, alertError, btnPrimary, btnSecondary } from "@/components/settings/ui";
import { useI18n } from "@/lib/i18n";

/** One-click Kilo Gateway best-free model selector: replaces digging through dozens of raw free IDs. */
export function KiloQuickCard({ onActivated }: { onActivated?: () => void }) {
  const { t } = useI18n();
  const [report, setReport] = useState<KiloBestReport | null>(null);
  const [result, setResult] = useState<KiloAutoSetupResult | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    getKiloBest(false)
      .then(setReport)
      .catch(() => setReport(null));
  }, []);

  const autoPick = async () => {
    setBusy(true);
    setError(null);
    try {
      const res = await autoSetupKilo();
      setResult(res);
      setReport({ recommended: res.recommended, candidates: res.candidates, probed_at: Date.now() / 1000 });
      modelsChanged();
      onActivated?.();
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  };

  const candidates = report?.candidates ?? [];

  return (
    <Card
      title={t("Quick free start (Kilo Auto-Best)")}
      hint={t("Tests Kilo Gateway's top tool-capable free models in parallel and automatically activates the fastest reliable model — no account or manual model ID needed.")}
    >
      <div className="space-y-3">
        <div className="flex flex-wrap items-center gap-2">
          <button type="button" disabled={busy} onClick={autoPick} className={btnPrimary}>
            {busy ? t("Testing free models…") : t("Auto-pick best free model")}
          </button>
          {result?.activated && (
            <span className="text-sm font-medium text-emerald-700 dark:text-emerald-300">
              ✓ {t("Active:")} {result.activated.label}
              {result.recommended.latency_ms ? ` (${Math.round(result.recommended.latency_ms)} ms)` : ""}
            </span>
          )}
        </div>

        {error && <div className={alertError}>{error}</div>}

        {candidates.length > 0 && (
          <div className="grid gap-1.5 sm:grid-cols-2">
            {candidates.slice(0, 4).map((c) => {
              const isChosen = report?.recommended.model === c.model;
              return (
                <div
                  key={c.model}
                  className={`rounded-lg border px-3 py-2 text-xs ${
                    isChosen ? "border-accent bg-accent-soft/40" : "border-line bg-paper-2/40"
                  }`}
                >
                  <div className="flex items-center justify-between gap-2 font-medium">
                    <span className="truncate">{c.label}</span>
                    {c.ok === true && (
                      <span className="shrink-0 text-emerald-700 dark:text-emerald-300 tabular-nums">
                        {c.latency_ms ? `${Math.round(c.latency_ms)} ms` : "OK"}
                      </span>
                    )}
                    {c.ok === false && <span className="shrink-0 text-warn">{c.error || t("Busy")}</span>}
                  </div>
                  <div className="mt-0.5 truncate text-soft">{c.model}</div>
                </div>
              );
            })}
          </div>
        )}
      </div>
    </Card>
  );
}
