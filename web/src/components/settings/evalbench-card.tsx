"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import {
  getEval1Catalog,
  getEval1Run,
  getEvalBenchRuns,
  getEvalBenchSuite,
  listEval1Runs,
  runEvalBench,
  startEval1Run,
  stopEval1Run,
  type Eval1Catalog,
  type Eval1Run,
  type EvalBenchItem,
  type EvalBenchRun,
} from "@/lib/api";
import { Card } from "@/components/settings/ui";
import { useI18n } from "@/lib/i18n";

type Preset = "quick10" | "stratified30" | "categories" | "full";

/** Built-in Biomedical Benchmarks: EvalBench Lite (6 items) + Official Stanford Biomni-Eval1 (433 items). */
export function EvalBenchCard() {
  const { t } = useI18n();
  const [suite, setSuite] = useState<EvalBenchItem[]>([]);
  const [runs, setRuns] = useState<EvalBenchRun[]>([]);
  const [running, setRunning] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const [expanded, setExpanded] = useState<string | null>(null);

  // Biomni-Eval1 state
  const [catalog, setCatalog] = useState<Eval1Catalog | null>(null);
  const [eval1Runs, setEval1Runs] = useState<Eval1Run[]>([]);
  const [preset, setPreset] = useState<Preset>("quick10");
  const [execMode, setExecMode] = useState<"direct" | "agent">("direct");
  const [concurrency, setConcurrency] = useState<number>(3);
  const [selectedCats, setSelectedCats] = useState<string[]>([]);
  const [maxPerCat, setMaxPerCat] = useState<number>(5);
  const [eval1Err, setEval1Err] = useState<string | null>(null);
  const [starting1, setStarting1] = useState(false);
  const [activeRun, setActiveRun] = useState<Eval1Run | null>(null);
  const [onlyWrong, setOnlyWrong] = useState(false);
  const pollRef = useRef<ReturnType<typeof setInterval> | null>(null);

  const stopPoll = () => {
    if (pollRef.current !== null) {
      clearInterval(pollRef.current);
      pollRef.current = null;
    }
  };

  useEffect(() => {
    getEvalBenchSuite().then((r) => setSuite(r.suite)).catch(() => {});
    getEvalBenchRuns().then((r) => setRuns(r.runs)).catch(() => {});
    getEval1Catalog()
      .then((c) => {
        setCatalog(c);
        setSelectedCats(c.categories.map((x) => x.task_name));
      })
      .catch(() => {});
    listEval1Runs()
      .then((r) => {
        setEval1Runs(r.runs);
        const live = r.runs.find((x) => x.status === "running");
        if (live) {
          void openRunDetail(live.run_id);
        }
      })
      .catch(() => {});
    return () => stopPoll();
  }, []);

  const pollRun = (runId: string) => {
    stopPoll();
    pollRef.current = setInterval(async () => {
      try {
        const detail = await getEval1Run(runId);
        setActiveRun(detail);
        setEval1Runs((prev) => {
          const exists = prev.some((x) => x.run_id === detail.run_id);
          return exists ? prev.map((x) => (x.run_id === detail.run_id ? detail : x)) : [detail, ...prev];
        });
        if (detail.status !== "running") {
          stopPoll();
        }
      } catch {
        stopPoll();
      }
    }, 1500);
  };

  const openRunDetail = async (runId: string) => {
    try {
      const detail = await getEval1Run(runId);
      setActiveRun(detail);
      if (detail.status === "running") {
        pollRun(runId);
      }
    } catch (e) {
      setEval1Err(e instanceof Error ? e.message : String(e));
    }
  };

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

  const estimatedCount = useMemo(() => {
    if (!catalog) return preset === "quick10" ? 10 : preset === "stratified30" ? 30 : preset === "full" ? 433 : 0;
    if (preset === "quick10") return catalog.categories.length;
    if (preset === "stratified30") return catalog.categories.reduce((acc, c) => acc + Math.min(3, c.count), 0);
    if (preset === "full") return catalog.total;
    return catalog.categories
      .filter((c) => selectedCats.includes(c.task_name))
      .reduce((acc, c) => acc + Math.min(maxPerCat, c.count), 0);
  }, [catalog, preset, selectedCats, maxPerCat]);

  const startEval1 = async () => {
    setStarting1(true);
    setEval1Err(null);
    try {
      const run = await startEval1Run({
        preset,
        categories: preset === "categories" ? selectedCats : undefined,
        max_per_category: preset === "categories" ? maxPerCat : undefined,
        execution_mode: execMode,
        concurrency,
      });
      setActiveRun(run);
      setEval1Runs((prev) => [run, ...prev.filter((x) => x.run_id !== run.run_id)]);
      pollRun(run.run_id);
    } catch (e) {
      setEval1Err(e instanceof Error ? e.message : String(e));
    } finally {
      setStarting1(false);
    }
  };

  const stopActive = async () => {
    if (!activeRun) return;
    try {
      await stopEval1Run(activeRun.run_id);
    } catch (e) {
      setEval1Err(e instanceof Error ? e.message : String(e));
    }
  };

  const toggleCat = (name: string) => {
    setSelectedCats((prev) => (prev.includes(name) ? prev.filter((x) => x !== name) : [...prev, name]));
  };

  const anyRunning = activeRun?.status === "running";
  const pctDone = activeRun && activeRun.total > 0 ? Math.min(100, Math.round((100 * activeRun.completed) / activeRun.total)) : 0;
  const visibleResults = useMemo(() => {
    const list = activeRun?.results ?? [];
    return onlyWrong ? list.filter((r) => !r.correct) : list;
  }, [activeRun, onlyWrong]);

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

      {/* Official Stanford Biomni-Eval1 433-Question Suite */}
      <Card
        title="Biomni-Eval1 官方基准评测（433 题 · Stanford SNAP）"
        hint="基于本地配置的模型 API 异步执行（支持断点保存 JSONL 轨迹与单题追踪），可按 Token 预算灵活选择抽测规模与学科。参考基线：Biomni-A1 DbQA 74.4%（人类 74.7%），SeqQA 81.9%（人类 78.8%）。"
      >
        <div className="space-y-3 text-xs">
          {/* Preset selector */}
          <div className="flex flex-wrap items-center gap-2">
            {(
              [
                { id: "quick10", label: "快速抽测（10 题）" },
                { id: "stratified30", label: "分层均衡（30 题）" },
                { id: "categories", label: "按学科自选" },
                { id: "full", label: "全量官方集（433 题）" },
              ] as const
            ).map((opt) => (
              <button
                key={opt.id}
                type="button"
                disabled={anyRunning}
                onClick={() => setPreset(opt.id)}
                className={`rounded-full border px-3 py-1 transition ${
                  preset === opt.id
                    ? "border-accent bg-accent text-white dark:text-black font-medium"
                    : "border-line bg-paper text-soft hover:text-ink"
                }`}
              >
                {opt.label}
              </button>
            ))}
          </div>

          {/* Execution mode toggle */}
          <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-line bg-paper px-3 py-2">
            <div className="flex flex-wrap items-center gap-2">
              <span className="text-soft">执行模式：</span>
              <button
                type="button"
                disabled={anyRunning}
                onClick={() => setExecMode("direct")}
                className={`rounded-md px-2.5 py-1 ${execMode === "direct" ? "bg-accent/15 text-accent font-medium" : "text-soft hover:text-ink"}`}
              >
                纯模型直答（省 Token · 极速）
              </button>
              <button
                type="button"
                disabled={anyRunning}
                onClick={() => setExecMode("agent")}
                className={`rounded-md px-2.5 py-1 ${execMode === "agent" ? "bg-accent/15 text-accent font-medium" : "text-soft hover:text-ink"}`}
              >
                完整智能体（在任务窗口实时运行）
              </button>
            </div>
            <span className="font-mono text-soft">
              已选 {estimatedCount} 题 · {execMode === "direct" ? "约低消耗" : "高消耗 / 真实工具能力"}
            </span>
          </div>

          {/* Optional batch concurrency selector */}
          <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-line bg-paper px-3 py-2">
            <div className="flex flex-wrap items-center gap-1.5">
              <span className="text-soft">并发数（可选）：</span>
              {[1, 2, 3, 4, 6, 8, 12].map((n) => (
                <button
                  key={n}
                  type="button"
                  disabled={anyRunning}
                  onClick={() => setConcurrency(n)}
                  className={`rounded-md border px-2 py-0.5 font-mono transition ${
                    concurrency === n
                      ? "border-accent bg-accent/15 text-accent font-medium"
                      : "border-line text-soft hover:text-ink"
                  }`}
                >
                  {n}
                </button>
              ))}
            </div>
            <span className="text-soft">默认 3；8 路可提速 ~2.5×，请按 API 限流选择</span>
          </div>

          {/* Per-category picker when preset === 'categories' */}
          {preset === "categories" && catalog && (
            <div className="space-y-2 rounded-lg border border-line bg-paper p-3">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <span className="font-medium text-ink">选择评测学科（10 类）</span>
                <label className="flex items-center gap-1.5 text-soft">
                  <span>每类最多</span>
                  <input
                    type="number"
                    min={1}
                    max={50}
                    aria-label="每类最多题数"
                    value={maxPerCat}
                    onChange={(e) => setMaxPerCat(Math.max(1, Math.min(50, Number(e.target.value) || 1)))}
                    className="w-16 rounded border border-line bg-paper px-2 py-0.5 text-center font-mono text-ink"
                  />
                  <span>题</span>
                </label>
              </div>
              <div className="grid grid-cols-1 gap-1.5 sm:grid-cols-2">
                {catalog.categories.map((cat) => {
                  const checked = selectedCats.includes(cat.task_name);
                  return (
                    <label
                      key={cat.task_name}
                      className="flex cursor-pointer items-center justify-between gap-2 rounded border border-line px-2.5 py-1.5 hover:border-accent/60"
                    >
                      <span className="flex items-center gap-2">
                        <input
                          type="checkbox"
                          checked={checked}
                          onChange={() => toggleCat(cat.task_name)}
                        />
                        <span className="text-ink">{cat.label_zh}</span>
                      </span>
                      <span className="font-mono text-soft">
                        {cat.count} 题{cat.baseline_pct != null ? ` · 官方${cat.baseline_pct}%` : ""}
                      </span>
                    </label>
                  );
                })}
              </div>
            </div>
          )}

          {/* Action bar */}
          <div className="flex flex-wrap items-center justify-between gap-2">
            <span className="text-soft">
              {catalog?.downloaded ? "✓ 官方题库已本地缓存" : "首次运行时自动按需下载（约 112 KB）"}
            </span>
            <div className="flex items-center gap-2">
              {anyRunning && (
                <button
                  type="button"
                  onClick={() => void stopActive()}
                  className="rounded-lg border border-warn/60 px-3 py-1.5 text-xs font-medium text-warn hover:bg-warn/10"
                >
                  停止评测
                </button>
              )}
              <button
                type="button"
                disabled={starting1 || anyRunning || estimatedCount === 0}
                onClick={() => void startEval1()}
                className="rounded-lg bg-accent px-3.5 py-1.5 text-xs font-medium text-white dark:text-black disabled:opacity-50"
              >
                {anyRunning
                  ? `评测中 ${activeRun?.completed ?? 0}/${activeRun?.total ?? estimatedCount}…`
                  : starting1
                    ? "启动中…"
                    : `启动 Biomni-Eval1（${estimatedCount} 题）`}
              </button>
            </div>
          </div>
          {eval1Err && <p className="text-xs text-warn">{eval1Err}</p>}

          {/* Active / selected run progress & breakdown */}
          {activeRun && (
            <div className="space-y-3 rounded-lg border border-line bg-paper p-3">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="font-medium text-ink">
                  {activeRun.run_id} · {activeRun.model} · {activeRun.execution_mode === "agent" ? "智能体" : "直答"} ·{" "}
                  <span className="font-mono">
                    {activeRun.status === "running"
                      ? "运行中"
                      : activeRun.status === "done"
                        ? "已完成"
                        : activeRun.status === "stopped"
                          ? "已停止"
                          : "失败"}
                  </span>
                </div>
                <div className="font-mono text-ink">
                  {activeRun.correct}/{activeRun.completed} 正确（{activeRun.accuracy_pct}%）· 均耗时 {activeRun.avg_elapsed_s}s
                </div>
              </div>
              <div className="h-2 w-full overflow-hidden rounded-full bg-line">
                <div className="h-full bg-accent transition-all" style={{ width: `${pctDone}%` }} />
              </div>

              {activeRun.active_tasks && activeRun.active_tasks.length > 0 && (
                <div className="flex flex-wrap items-center gap-1.5 text-[11px]">
                  <span className="text-soft">正在任务窗口运行：</span>
                  {activeRun.active_tasks.map((at) => (
                    <a
                      key={at.conversation_id}
                      href={`/?c=${encodeURIComponent(at.conversation_id)}`}
                      className="rounded-full border border-accent/40 bg-accent/10 px-2.5 py-0.5 font-mono text-accent hover:bg-accent/20"
                    >
                      #{at.instance_id} [{at.task_name}] ↗
                    </a>
                  ))}
                </div>
              )}

              {activeRun.by_category.length > 0 && (
                <div className="overflow-x-auto">
                  <table className="w-full border-collapse text-left text-xs">
                    <thead>
                      <tr className="border-b border-line text-soft">
                        <th className="p-1.5 font-medium">学科</th>
                        <th className="p-1.5 font-medium">得分</th>
                        <th className="p-1.5 font-medium">官方基线</th>
                        <th className="p-1.5 font-medium">均耗时</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-line">
                      {activeRun.by_category.map((row) => (
                        <tr key={row.task_name}>
                          <td className="p-1.5">{row.label_zh}</td>
                          <td className="p-1.5 font-mono">
                            {row.correct}/{row.total} ({row.accuracy_pct}%)
                          </td>
                          <td className="p-1.5 font-mono text-soft">
                            {row.baseline_pct != null ? `${row.baseline_pct}%` : "—"}
                          </td>
                          <td className="p-1.5 font-mono text-soft">{row.avg_elapsed_s}s</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}

              {activeRun.results && activeRun.results.length > 0 && (
                <div className="space-y-2 border-t border-line pt-2">
                  <div className="flex items-center justify-between">
                    <span className="font-medium text-ink">单题追踪（{visibleResults.length}）</span>
                    <label className="flex cursor-pointer items-center gap-1.5 text-soft">
                      <input
                        type="checkbox"
                        checked={onlyWrong}
                        onChange={(e) => setOnlyWrong(e.target.checked)}
                      />
                      仅看错题
                    </label>
                  </div>
                  <ul className="max-h-72 space-y-1.5 overflow-y-auto pr-1">
                    {visibleResults.map((item) => (
                      <li key={item.instance_id} className="rounded border border-line bg-canvas p-2">
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <span className="font-medium">
                            {item.correct ? "✓" : "✕"} #{item.instance_id} [{item.task_name}]
                          </span>
                          <span className="flex items-center gap-2 font-mono text-soft">
                            <span>
                              {item.elapsed_s}s{item.tool_calls?.length ? ` · ${item.tool_calls.length} 次工具` : ""}
                            </span>
                            {item.conversation_id && (
                              <a
                                href={`/?c=${encodeURIComponent(item.conversation_id)}`}
                                className="text-accent hover:underline"
                              >
                                打开任务窗口 ↗
                              </a>
                            )}
                          </span>
                        </div>
                        <p className="mt-1 font-mono text-[11px] text-soft">
                          标准答案: <span className="text-ink">{item.gold}</span> · 模型回答:{" "}
                          <span className={item.correct ? "text-emerald-600" : "text-warn"}>{item.extracted || "—"}</span>
                        </p>
                        {item.error && <p className="mt-0.5 text-[11px] text-warn">{item.error}</p>}
                      </li>
                    ))}
                  </ul>
                </div>
              )}
            </div>
          )}

          {/* Eval1 history */}
          {eval1Runs.length > 0 && (
            <div className="space-y-1.5 border-t border-line pt-2">
              <div className="font-medium text-ink">Biomni-Eval1 历史记录</div>
              <div className="overflow-x-auto">
                <table className="w-full border-collapse text-left text-xs">
                  <thead>
                    <tr className="border-b border-line text-soft">
                      <th className="p-1.5 font-medium">ID</th>
                      <th className="p-1.5 font-medium">模式</th>
                      <th className="p-1.5 font-medium">进度</th>
                      <th className="p-1.5 font-medium">准确率</th>
                      <th className="p-1.5 font-medium">均耗时</th>
                      <th className="p-1.5" />
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-line">
                    {eval1Runs.map((r) => (
                      <tr key={r.run_id}>
                        <td className="p-1.5 font-mono">{r.run_id}</td>
                        <td className="p-1.5">{r.execution_mode === "agent" ? "智能体" : "直答"}</td>
                        <td className="p-1.5 font-mono">
                          {r.completed}/{r.total}
                        </td>
                        <td className="p-1.5 font-mono">{r.accuracy_pct}%</td>
                        <td className="p-1.5 font-mono text-soft">{r.avg_elapsed_s}s</td>
                        <td className="p-1.5 text-right">
                          <button
                            type="button"
                            onClick={() => void openRunDetail(r.run_id)}
                            className="text-accent hover:underline"
                          >
                            详情
                          </button>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          )}
        </div>
      </Card>
    </div>
  );
}
