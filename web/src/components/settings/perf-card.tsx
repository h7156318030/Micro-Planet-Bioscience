"use client";

import { useEffect, useMemo, useState } from "react";
import {
  callFastConnector,
  getExecutionPorts,
  getFastConnectors,
  getPerfStats,
  type ExecutionPortsStatus,
  type FastConnectorInfo,
  type PerfStats,
} from "@/lib/api";
import { Card, alertError, btnSecondary } from "@/components/settings/ui";
import { useI18n } from "@/lib/i18n";

const DOMAIN_LABELS: Record<string, string> = {
  web: "Web",
  literature: "Literature",
  protein: "Protein",
  structure: "Structure",
  genomics: "Genomics",
  genetics: "Genetics",
  drug: "Drug",
  clinical: "Clinical",
  pathway: "Pathway",
  cancer: "Cancer",
  cell: "Cell",
  ontology: "Ontology",
  omics: "Omics",
  modeling: "Modeling",
};

function domainLabel(raw: string, t: (k: string) => string): string {
  const key = DOMAIN_LABELS[raw.toLowerCase()] ?? (raw ? raw[0].toUpperCase() + raw.slice(1) : "General");
  return t(key);
}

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
    <div className="min-w-0 rounded-lg border border-line bg-paper-2/50 px-3 py-2">
      <div className="text-xs text-ink-2">{label}</div>
      <div className="mt-0.5 break-words text-base font-semibold tabular-nums">{value}</div>
      {sub && <div className="mt-0.5 break-words text-[11px] leading-snug text-ink-2 tabular-nums">{sub}</div>}
    </div>
  );
}

type SpeedTestSummary = {
  connector: string;
  firstMs: number;
  secondMs: number;
  ratio: number;
  ok: boolean;
  note?: string;
};

/** Live runtime telemetry for the v0.2.1 high-speed research engine (SQLite HTTP TTL cache, 38 zero-code-gen biomedical connectors, Exa web search, Jev System-1 screening, Rust ripgrep, warm PyKernel, kernel guards). */
export function PerfCard() {
  const { t } = useI18n();
  const [stats, setStats] = useState<PerfStats | null>(null);
  const [ports, setPorts] = useState<ExecutionPortsStatus | null>(null);
  const [connectors, setConnectors] = useState<FastConnectorInfo[]>([]);
  const [showConnectors, setShowConnectors] = useState(false);
  const [domainFilter, setDomainFilter] = useState("all");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [testing, setTesting] = useState(false);
  const [speedResult, setSpeedResult] = useState<SpeedTestSummary | null>(null);

  const load = () => {
    setBusy(true);
    setError(null);
    Promise.all([
      getPerfStats(),
      getExecutionPorts().catch(() => null),
    ])
      .then(([s, p]) => {
        setStats(s);
        if (p) setPorts(p);
      })
      .catch((e) => setError(e instanceof Error ? e.message : String(e)))
      .finally(() => setBusy(false));
  };

  useEffect(() => {
    load();
  }, []);

  const toggleConnectors = async () => {
    const next = !showConnectors;
    setShowConnectors(next);
    if (next && connectors.length === 0) {
      try {
        const res = await getFastConnectors();
        setConnectors(res.connectors || []);
      } catch (e) {
        setError(e instanceof Error ? e.message : String(e));
      }
    }
  };

  const runCacheSpeedTest = async () => {
    setTesting(true);
    setError(null);
    setSpeedResult(null);
    try {
      const params = { query: "TP53", limit: 2 };
      const r1 = await callFastConnector("uniprot_search", params);
      const r2 = await callFastConnector("uniprot_search", params);
      const firstMs = Math.max(0.1, Number(r1.elapsed_ms || 0));
      const secondMs = Math.max(0.1, Number(r2.elapsed_ms || 0));
      setSpeedResult({
        connector: "uniprot_search(TP53)",
        firstMs: Number(firstMs.toFixed(1)),
        secondMs: Number(secondMs.toFixed(1)),
        ratio: firstMs / secondMs,
        ok: Boolean(r1.ok && r2.ok),
        note: !r1.ok ? String((r1.result as { error?: string })?.error || "") : undefined,
      });
      load();
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setTesting(false);
    }
  };

  const domains = useMemo(() => {
    const counts: Record<string, number> = {};
    for (const c of connectors) {
      const d = c.domain || "general";
      counts[d] = (counts[d] || 0) + 1;
    }
    return Object.entries(counts).sort((a, b) => b[1] - a[1]);
  }, [connectors]);

  const visibleConnectors = useMemo(() => {
    if (domainFilter === "all") return connectors;
    return connectors.filter((c) => c.domain === domainFilter);
  }, [connectors, domainFilter]);

  const totalKernels = (stats?.warm_kernel_hits ?? 0) + (stats?.cold_kernel_boots ?? 0);
  const httpHits = stats?.http_cache_hits ?? 0;
  const httpMisses = stats?.http_cache_misses ?? 0;
  const httpSavedKb = ((stats?.http_bytes_saved ?? 0) / 1024).toFixed(1);
  const toolHits = stats?.tool_cache_hits ?? 0;
  const toolMisses = stats?.tool_cache_misses ?? 0;
  const toolEntries = stats?.tool_cache_entries ?? 0;
  const toolSavedKb = ((stats?.tool_bytes_saved ?? 0) / 1024).toFixed(1);
  const externalHarnesses = stats?.external_harnesses_available ?? [];
  const jevActive = Boolean(ports?.jev_provider?.available || stats?.engines.jev_classifier);

  return (
    <Card
      title={t("Performance & accelerators")}
      hint={t("Live status of SQLite HTTP TTL cache, 38 zero-code-gen biomedical connectors, Exa semantic search, Jev System-1 screening, Rust accelerators, and warm Python kernel pool.")}
    >
      <div className="space-y-3">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div className="flex flex-wrap gap-1.5">
            {stats && (
              <>
                {stats.engines.http_ttl_cache !== undefined && (
                  <EngineBadge
                    label={t("HTTP TTL cache")}
                    active={Boolean(stats.engines.http_ttl_cache)}
                    detail={`${stats.http_cache_entries ?? 0}`}
                  />
                )}
                {stats.engines.fast_connectors !== undefined && (
                  <EngineBadge
                    label={t("Direct connectors")}
                    active={Boolean(stats.engines.fast_connectors)}
                    detail={`${stats.fast_connectors_count ?? 38}`}
                  />
                )}
                <EngineBadge
                  label={t("Tool gateway cache")}
                  active
                  detail={`${toolEntries}`}
                />
                {stats.engines.exa_search !== undefined && (
                  <EngineBadge
                    label={t("Exa web search")}
                    active={Boolean(stats.engines.exa_search)}
                  />
                )}
                {stats.engines.admission_freeze !== undefined && (
                  <EngineBadge
                    label={t("80/20 freeze")}
                    active={Boolean(stats.engines.admission_freeze)}
                  />
                )}
                {stats.engines.kernel_guards !== undefined && (
                  <EngineBadge
                    label={t("Kernel guards")}
                    active={Boolean(stats.engines.kernel_guards)}
                  />
                )}
                <EngineBadge
                  label={t("Jev System-1")}
                  active={jevActive}
                  detail={jevActive ? (ports?.jev_provider?.model ?? t("active")) : t("fallback")}
                />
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
          <div className="flex shrink-0 flex-wrap items-center gap-2">
            <button
              type="button"
              onClick={runCacheSpeedTest}
              disabled={testing || busy}
              className={btnSecondary}
            >
              {testing ? t("Testing cache…") : t("Test cache speed")}
            </button>
            <button
              type="button"
              onClick={load}
              disabled={busy}
              className={btnSecondary}
            >
              {busy ? t("Refreshing…") : t("Refresh")}
            </button>
          </div>
        </div>

        {error && <div className={alertError}>{error}</div>}

        {speedResult && (
          <div className="rounded-lg border border-emerald-500/30 bg-emerald-500/5 px-3 py-2 text-xs text-ink">
            <span className="font-medium">{t("Live connector cache benchmark")}:</span>{" "}
            <code className="rounded bg-paper-2 px-1 py-0.5">{speedResult.connector}</code>{" "}
            — {t("1st call")} <strong>{speedResult.firstMs} ms</strong> → {t("2nd cached call")}{" "}
            <strong>{speedResult.secondMs} ms</strong> (
            {speedResult.ratio >= 1.2 ? `${Math.round(speedResult.ratio)}x` : t("cached")})
            {speedResult.note && <span className="ml-2 text-ink-2">({speedResult.note})</span>}
          </div>
        )}

        {stats && (
          <>
            <div className="grid grid-cols-2 gap-2 lg:grid-cols-4">
              <MetricTile
                label={t("HTTP cache hit")}
                value={httpHits + httpMisses > 0 ? `${stats.http_cache_hit_pct ?? 0}%` : t("Ready")}
                sub={
                  httpHits === 1
                    ? t("{hits} hit · {kb} KB saved", { hits: httpHits, kb: httpSavedKb })
                    : t("{hits} hits · {kb} KB saved", { hits: httpHits, kb: httpSavedKb })
                }
              />
              <MetricTile
                label={t("Tool gateway cache")}
                value={toolHits + toolMisses > 0 ? `${stats.tool_cache_hit_pct ?? 0}%` : t("Ready")}
                sub={t("{entries} cached · {kb} KB saved", { entries: toolEntries, kb: toolSavedKb })}
              />
              <MetricTile
                label={t("Direct connectors")}
                value={`${stats.fast_connectors_count ?? 38}`}
                sub={t("{n} cached entries", { n: stats.http_cache_entries ?? 0 })}
              />
              <MetricTile
                label={t("Prompt cache hit")}
                value={`${stats.cache_hit_pct}%`}
                sub={t("{n} cached tokens", { n: stats.cache_read_tokens.toLocaleString() })}
              />
            </div>

            <div className="grid grid-cols-2 gap-2 lg:grid-cols-4">
              <MetricTile
                label={t("Warm kernel hit")}
                value={totalKernels > 0 ? `${stats.warm_kernel_hit_pct}%` : t("Ready")}
                sub={t("{warm} warm / {cold} cold", {
                  warm: stats.warm_kernel_hits,
                  cold: stats.cold_kernel_boots,
                })}
              />
              <MetricTile
                label={t("Avg TTFT")}
                value={stats.avg_ttft_ms != null ? `${stats.avg_ttft_ms} ms` : "—"}
                sub={t("{n} LLM calls", { n: stats.llm_calls })}
              />
              <MetricTile
                label={t("Execution ports")}
                value={externalHarnesses.length > 0 ? `${t("Built-in")} + ${externalHarnesses.length}` : t("Built-in")}
                sub={externalHarnesses.length > 0 ? externalHarnesses.join(", ") : t("Built-in harness active")}
              />
              <MetricTile
                label={t("Jev System-1")}
                value={jevActive ? t("Connected") : t("Fallback")}
                sub={jevActive ? (ports?.jev_provider?.provider ?? "jev") : t("4-way local classifier")}
              />
            </div>
          </>
        )}

        <div className="border-t border-line pt-2.5">
          <button
            type="button"
            onClick={toggleConnectors}
            className="text-xs font-medium text-accent hover:underline"
          >
            {showConnectors
              ? t("Hide 38 direct research connectors")
              : t("Browse 38 direct research connectors")}
          </button>

          {showConnectors && (
            <div className="mt-2.5 space-y-2">
              <div className="flex flex-wrap gap-1.5">
                <button
                  type="button"
                  onClick={() => setDomainFilter("all")}
                  className={`rounded-full border px-2.5 py-0.5 text-xs ${
                    domainFilter === "all"
                      ? "border-accent bg-accent/10 text-accent"
                      : "border-line bg-paper-2 text-ink-2"
                  }`}
                >
                  {t("All")} ({connectors.length})
                </button>
                {domains.map(([d, n]) => (
                  <button
                    key={d}
                    type="button"
                    onClick={() => setDomainFilter(d)}
                    className={`rounded-full border px-2.5 py-0.5 text-xs ${
                      domainFilter === d
                        ? "border-accent bg-accent/10 text-accent"
                        : "border-line bg-paper-2 text-ink-2"
                    }`}
                  >
                    {domainLabel(d, t)} ({n})
                  </button>
                ))}
              </div>
              <div className="grid max-h-56 grid-cols-1 gap-1.5 overflow-y-auto pr-1 sm:grid-cols-2">
                {visibleConnectors.map((c) => (
                  <div
                    key={c.id}
                    className="rounded-md border border-line bg-paper-2/40 px-2.5 py-1.5 text-xs"
                  >
                    <div className="flex items-center justify-between gap-2">
                      <code className="font-semibold text-ink">{c.id}</code>
                      <span className="shrink-0 rounded bg-paper-2 px-1.5 py-0.5 text-[10px] text-ink-2">
                        {domainLabel(c.domain, t)}
                      </span>
                    </div>
                    <div className="mt-0.5 line-clamp-2 text-[11px] text-ink-2">{t(c.description)}</div>
                  </div>
                ))}
              </div>
            </div>
          )}
        </div>
      </div>
    </Card>
  );
}
