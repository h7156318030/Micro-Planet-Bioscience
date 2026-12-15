"use client";

import { useEffect, useState } from "react";
import { getPerfStats, type PerfStats } from "@/lib/api";
import { Card, alertError, btnSecondary } from "@/components/settings/ui";
import { useI18n } from "@/lib/i18n";

function EngineBadge({ label, active, detail }: { label: string; active: boolean; detail?: string }) {
  return (
    <span
      className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 text-xs ${
        active
          ? "border-emerald-500/30 bg-emerald-500/10 text-emerald-700 dark:text-emerald-300"
          : "border-line bg-paper-2 text-ink-2"
      }`}
    >
      <span className={`h-1.5 w-1.5 rounded-full ${active ? "bg-emerald-500" : "bg-ink-2/40"}`} aria-hidden />
      <span>{label}</span>
      {detail && <span className="opacity-75">({detail})</span>}
    </span>
  );
}

function MetricTile({ label, value, sub }: { label: string; value: string; sub?: string }) {
  return (
    <div className="rounded-lg border border-line bg-paper-2/50 px-3 py-2">
      <div className="text-xs text-ink-2">{label}</div>
      <div className="mt-0.5 text-base font-semibold tabular-nums">{value}</div>
      {sub && <div className="mt-0.5 text-[11px] text-ink-2 tabular-nums">{sub}</div>}
    </div>
  );
}

/** Live runtime telemetry for the v0.1.8 performance accelerators (Rust ripgrep, orjson, warm PyKernel, prompt caching, Code Mode SDK). */
export function PerfCard() {
  const { t } = useI18n();
  const [stats, setStats] = useState<PerfStats | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const load = () => {
    setBusy(true);
    setError(null);
    getPerfStats()
      .then(setStats)
      .catch((e) => setError(e instanceof Error ? e.message : String(e)))
      .finally(() => setBusy(false));
  };

  useEffect(() => {
    load();
  }, []);

  const totalKernels = (stats?.warm_kernel_hits ?? 0) + (stats?.cold_kernel_boots ?? 0);
  const totalSearches = (stats?.rg_searches ?? 0) + (stats?.python_searches ?? 0);

  return (
    <Card
      title={t("Performance & accelerators")}
      hint={t("Live status of built-in Rust accelerators, warm Python kernel pool, prompt cache, and parallel biomedical SDK.")}
    >
      <div className="space-y-3">
        <div className="flex items-center justify-between gap-3">
          <div className="flex flex-wrap gap-1.5">
            {stats && (
              <>
                <EngineBadge
                  label={t("Code Mode SDK")}
                  active={stats.engines.code_mode_sdk}
                />
                <EngineBadge
                  label={t("Rust ripgrep")}
                  active={stats.engines.ripgrep}
                  detail={stats.engines.ripgrep ? t("active") : t("fallback")}
                />
                <EngineBadge
                  label={t("JSON engine")}
                  active={stats.engines.json === "orjson"}
                  detail={stats.engines.json}
                />
                <EngineBadge
                  label={t("Prompt caching")}
                  active={stats.engines.prompt_caching}
                />
                <EngineBadge
                  label={t("HTTP connection pool")}
                  active={stats.engines.http_pooling}
                />
                <EngineBadge
                  label={t("uv installer")}
                  active={stats.engines.uv}
                  detail={stats.engines.uv ? t("active") : "pip"}
                />
                {stats.engines.auto_compaction !== undefined && (
                  <EngineBadge
                    label={t("Auto compaction")}
                    active={Boolean(stats.engines.auto_compaction)}
                  />
                )}
                {stats.engines.lazy_startup !== undefined && (
                  <EngineBadge
                    label={t("Lazy startup")}
                    active={Boolean(stats.engines.lazy_startup)}
                    detail={stats.startup_ms != null ? `${Math.round(stats.startup_ms)}ms` : undefined}
                  />
                )}
              </>
            )}
          </div>
          <button
            type="button"
            onClick={load}
            disabled={busy}
            className={`${btnSecondary} shrink-0`}
          >
            {busy ? t("Refreshing…") : t("Refresh")}
          </button>
        </div>

        {error && <div className={alertError}>{error}</div>}

        {stats && (
          <div className="grid grid-cols-2 gap-2 sm:grid-cols-4">
            <MetricTile
              label={t("Avg TTFT")}
              value={stats.avg_ttft_ms != null ? `${stats.avg_ttft_ms} ms` : "—"}
              sub={t("{n} LLM calls", { n: stats.llm_calls })}
            />
            <MetricTile
              label={t("Prompt cache hit")}
              value={`${stats.cache_hit_pct}%`}
              sub={t("{n} cached tokens", { n: stats.cache_read_tokens.toLocaleString() })}
            />
            <MetricTile
              label={t("Warm kernel hit")}
              value={totalKernels > 0 ? `${stats.warm_kernel_hit_pct}%` : t("Ready")}
              sub={t("{warm} warm / {cold} cold", {
                warm: stats.warm_kernel_hits,
                cold: stats.cold_kernel_boots,
              })}
            />
            <MetricTile
              label={t("Accelerated ops")}
              value={`${stats.rg_searches + stats.mpb_parallel_tasks}`}
              sub={t("{rg}/{total} rg · {par} parallel", {
                rg: stats.rg_searches,
                total: totalSearches,
                par: stats.mpb_parallel_tasks,
              })}
            />
          </div>
        )}
      </div>
    </Card>
  );
}
