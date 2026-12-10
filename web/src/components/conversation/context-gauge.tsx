"use client";

import { useEffect, useState } from "react";
import { getModels, type LlmContext, type TaskRecord } from "@/lib/api";
import { onReportedScale } from "@/lib/context-scale";
import { useI18n } from "@/lib/i18n";

type LatestCall = {
  used: number;
  model: string;
  effort: string | null;
  output: number | null;
  reasoning: number | null;
  cached: number | null;
  seconds: number;
  context: LlmContext | null;
};

/** The latest model call in the conversation. Each call carries the whole conversation so far, so its input tokens are the context in use. */
export function latestCall(turns: TaskRecord[]): LatestCall | null {
  for (let i = turns.length - 1; i >= 0; i--) {
    const events = turns[i].events;
    for (let j = events.length - 1; j >= 0; j--) {
      const e = events[j];
      if (e.type === "llm" && typeof e.input_tokens === "number") {
        return {
          used: e.input_tokens,
          model: e.model,
          effort: e.effort,
          output: e.output_tokens,
          reasoning: e.reasoning_tokens,
          cached: e.cached_tokens ?? null,
          seconds: e.seconds,
          context: e.context ?? null,
        };
      }
    }
  }
  return null;
}

/** Every model call in order: the context it reported, and the full history it would have taken without the shortening, on the same scale. */
export function callSeries(turns: TaskRecord[]): { current: number; full: number }[] {
  const out: { current: number; full: number }[] = [];
  for (const turn of turns) {
    for (const e of turn.events) {
      if (e.type === "llm" && typeof e.input_tokens === "number") {
        const ctx = e.context;
        const full = ctx ? ctx.full_history * onReportedScale(ctx, e.input_tokens).k : e.input_tokens;
        out.push({ current: e.input_tokens, full });
      }
    }
  }
  return out;
}

/** Totals over every model call in the conversation. */
export function conversationTotals(turns: TaskRecord[]): { calls: number; input: number; output: number } {
  let calls = 0;
  let input = 0;
  let output = 0;
  for (const turn of turns) {
    for (const e of turn.events) {
      if (e.type !== "llm") continue;
      calls += 1;
      input += e.input_tokens ?? 0;
      output += e.output_tokens ?? 0;
    }
  }
  return { calls, input, output };
}

/** Compact token count: 24890 -> "25k", 1200000 -> "1.2M", 512 -> "512". */
export function formatTokens(n: number): string {
  if (n >= 1_000_000) return `${(n / 1_000_000).toFixed(n % 1_000_000 ? 1 : 0)}M`;
  if (n >= 1_000) return `${Math.round(n / 1_000)}k`;
  return String(Math.round(n));
}

type PartKey = "system" | "tools" | "messages" | "tool_calls" | "tool_results" | "other";
const PARTS: { key: PartKey; label: string; hex: string }[] = [
  { key: "system", label: "System instructions", hex: "#10b981" },
  { key: "tools", label: "Tool definitions", hex: "#fbbf24" },
  { key: "messages", label: "Messages", hex: "#8b5cf6" },
  { key: "tool_calls", label: "Tool calls", hex: "#3b82f6" },
  { key: "tool_results", label: "Tool results", hex: "#06b6d4" },
  { key: "other", label: "Not itemised", hex: "#94a3b8" },
];

/** The context over the conversation's model calls: what the model saw (blue) against the full history it would have seen (red). */
function TrendChart({ values, contextLabel, historyLabel, threshold }: { values: { current: number; full: number }[]; contextLabel: string; historyLabel: string; threshold?: number | null }) {
  const w = 640;
  const h = 190;
  const pl = 52;
  const pr = 12;
  const pt = 12;
  const pb = 24;
  const max = Math.max(1, threshold ?? 0, ...values.map((v) => Math.max(v.current, v.full)));
  const n = values.length;
  const x = (i: number) => pl + (n <= 1 ? (w - pl - pr) / 2 : (i * (w - pl - pr)) / (n - 1));
  const y = (v: number) => pt + (h - pt - pb) - (v / max) * (h - pt - pb);
  const line = (key: "current" | "full") => values.map((v, i) => `${i === 0 ? "M" : "L"}${x(i)},${y(v[key])}`).join(" ");
  const area = `${line("current")} L${x(n - 1)},${h - pb} L${x(0)},${h - pb} Z`;
  return (
    <div>
      <svg viewBox={`0 0 ${w} ${h}`} className="w-full text-ink-2" role="img" aria-label={contextLabel}>
        {[0, 0.5, 1].map((f) => (
          <line key={f} x1={pl} x2={w - pr} y1={y(max * f)} y2={y(max * f)} stroke="currentColor" strokeOpacity="0.12" />
        ))}
        <text x={pl - 8} y={y(max) + 4} textAnchor="end" fontSize="11" fill="currentColor">
          {formatTokens(max)}
        </text>
        <text x={pl - 8} y={h - pb + 4} textAnchor="end" fontSize="11" fill="currentColor">
          0
        </text>
        <text x={pl} y={h - 4} fontSize="11" fill="currentColor">
          1
        </text>
        <text x={w - pr} y={h - 4} textAnchor="end" fontSize="11" fill="currentColor">
          {n}
        </text>
        {threshold ? (
          <g>
            <line x1={pl} x2={w - pr} y1={y(threshold)} y2={y(threshold)} stroke="#f59e0b" strokeDasharray="4 4" strokeWidth="1.2" />
            <text x={w - pr} y={y(threshold) - 4} textAnchor="end" fontSize="11" fill="#b45309">
              {formatTokens(threshold)}
            </text>
          </g>
        ) : null}
        {n > 1 && <path d={area} fill="#3b82f6" fillOpacity="0.12" />}
        {n > 1 && <path d={line("full")} fill="none" stroke="#ef4444" strokeWidth="1.5" />}
        {n > 1 && <path d={line("current")} fill="none" stroke="#3b82f6" strokeWidth="2" />}
        {values.map((v, i) => (
          <circle key={i} cx={x(i)} cy={y(v.current)} r={n > 30 ? 1.5 : 3} fill="#3b82f6" />
        ))}
      </svg>
      <div className="mt-1 flex flex-wrap gap-4 text-xs text-soft">
        <span className="flex items-center gap-1.5">
          <span className="h-0.5 w-4 bg-[#3b82f6]" aria-hidden="true" />
          {contextLabel}
        </span>
        <span className="flex items-center gap-1.5">
          <span className="h-0.5 w-4 bg-[#ef4444]" aria-hidden="true" />
          {historyLabel}
        </span>
      </div>
    </div>
  );
}

/** Where the latest request's tokens go, by part, as a ring. */
function Ring({ parts, total, centre, estimated }: { parts: { label: string; value: number; hex: string }[]; total: number; centre: string; estimated: string }) {
  const r = 38;
  const c = 2 * Math.PI * r;
  let offset = 0;
  return (
    <svg viewBox="0 0 100 100" className="size-32 shrink-0" role="img" aria-label={estimated}>
      <circle cx="50" cy="50" r={r} fill="none" stroke="currentColor" strokeOpacity="0.08" strokeWidth="14" />
      {parts
        .filter((p) => p.value > 0)
        .map((p) => {
          const len = (p.value / Math.max(total, 1)) * c;
          const arc = (
            <circle
              key={p.label}
              cx="50"
              cy="50"
              r={r}
              fill="none"
              stroke={p.hex}
              strokeWidth="14"
              strokeDasharray={`${len} ${c}`}
              strokeDashoffset={-offset}
              transform="rotate(-90 50 50)"
            />
          );
          offset += len;
          return arc;
        })}
      <text x="50" y="50" textAnchor="middle" fontSize="13" fontWeight="600" fill="currentColor">
        {centre}
      </text>
      <text x="50" y="63" textAnchor="middle" fontSize="7" fill="currentColor" opacity="0.6">
        {estimated}
      </text>
    </svg>
  );
}

/**
 * The context gauge in the composer shows how much of the model's context window the conversation uses (the latest call's input tokens).
 * A click opens the context usage panel: how the context grew over the conversation, how much the shortening saves, what the latest request
 * carried by part, the latest call's own figures and the conversation's totals.
 */
export function ContextGauge({ turns, modelKey }: { turns: TaskRecord[]; modelKey: string }) {
  const { t } = useI18n();
  // The service's own numbers for the active model: the most it takes (max) and its working window (working).
  const [info, setInfo] = useState<{ model: string | null; max: number | null; working: number | null }>({ model: null, max: null, working: null });
  const [open, setOpen] = useState(false);

  useEffect(() => {
    let alive = true;
    getModels()
      .then((m) => {
        const active = m.models.find((x) => x.id === m.active.id);
        if (alive)
          setInfo({
            model: m.active.model ?? null,
            max: active?.price?.context ?? active?.max_context_window ?? active?.context_window ?? null,
            working: active?.context_window ?? null,
          });
      })
      .catch(() => alive && setInfo({ model: null, max: null, working: null }));
    return () => {
      alive = false;
    };
  }, [modelKey]);
  // the percentage uses the most the provider's model list gives for the active model
  const windowSize = info.max;

  // Escape closes the panel.
  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && setOpen(false);
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [open]);

  const latest = latestCall(turns);
  const totals = conversationTotals(turns);
  const series = callSeries(turns);
  const percent = latest && windowSize ? Math.min(100, Math.round((latest.used / windowSize) * 100)) : null;
  const label = latest ? (percent !== null ? `${percent}%` : formatTokens(latest.used)) : "–";

  const parts = latest?.context ?? null;
  // the parts are counted locally and scaled to the input the service reported, so they add up to the reported figure
  const { k, counted } = parts && latest ? onReportedScale(parts, latest.used) : { k: 1, counted: 0 };
  const values: Record<PartKey, number> = {
    system: (parts?.system ?? 0) * k,
    tools: (parts?.tools ?? 0) * k,
    messages: (parts?.messages ?? 0) * k,
    tool_calls: (parts?.tool_calls ?? 0) * k,
    tool_results: (parts?.tool_results ?? 0) * k,
    other: latest ? Math.max(0, latest.used - counted * k) : 0,
  };
  const fullShown = parts ? parts.full_history * k : 0;
  // the shortening: the full history against what the model is given, both counted the same way, so the scale cancels out
  const ratio = parts && counted > 0 ? parts.full_history / counted : 1;
  const savedPct = Math.round((1 - 1 / ratio) * 100);
  const shortening = ratio >= 1.2 ? "significant" : ratio >= 1.05 ? "slight" : "none";

  return (
    <>
      <button
        type="button"
        aria-haspopup="dialog"
        aria-label={t("Context usage")}
        title={t("Context usage: click for the detail")}
        onClick={() => setOpen(true)}
        className="flex h-8 items-center gap-1.5 rounded-full border border-line px-2.5 text-xs tabular-nums text-soft hover:border-accent hover:text-ink"
      >
        <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" aria-hidden="true">
          <path d="M12 3a9 9 0 1 0 9 9" />
          <path d="M12 7v5l3 2" />
        </svg>
        {label}
      </button>

      {open && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/30 p-4" onMouseDown={() => setOpen(false)}>
          <div
            role="dialog"
            aria-modal="true"
            aria-label={t("Context usage")}
            onMouseDown={(e) => e.stopPropagation()}
            className="max-h-[88vh] w-full max-w-2xl overflow-y-auto rounded-2xl border border-line bg-panel p-5 text-sm shadow-xl"
          >
            <div className="flex items-start justify-between gap-3">
              <div>
                <h2 className="font-serif text-xl font-semibold">{t("Context usage")}</h2>
                <p className="mt-0.5 text-xs text-soft">{t("What the model reads in this conversation, and how it grows.")}</p>
              </div>
              <button type="button" onClick={() => setOpen(false)} aria-label={t("Close")} className="grid size-8 place-items-center rounded-md text-soft hover:bg-card hover:text-ink">
                ✕
              </button>
            </div>

            {!latest && <p className="mt-6 text-soft">{t("No model call yet. The context is filled by the first question.")}</p>}

            {latest && (
              <div className="mt-4 space-y-6">
                <section>
                  <div className="flex flex-wrap items-baseline gap-3">
                    <span className="font-serif text-3xl font-semibold tabular-nums">{percent !== null ? `${percent}%` : formatTokens(latest.used)}</span>
                    <span className="text-soft tabular-nums">
                      {percent !== null && windowSize
                        ? t("{used} of {size} tokens in the latest request", { used: formatTokens(latest.used), size: formatTokens(windowSize) })
                        : t("{used} tokens in the latest request. The window size of this model is not known.", { used: formatTokens(latest.used) })}
                    </span>
                  </div>
                  {percent !== null && (
                    <div className="mt-2 h-2 overflow-hidden rounded-full bg-bg-200">
                      <div className="h-full bg-[#3b82f6]" style={{ width: `${percent}%` }} />
                    </div>
                  )}
                </section>

                <section>
                  <h3 className="text-xs font-medium uppercase tracking-wider text-soft">{t("How the context grew")}</h3>
                  {series.length > 0 ? (
                    <div className="mt-2">
                      <TrendChart values={series} contextLabel={t("Context sent to the model (reported)")} historyLabel={t("Full history (estimate)")} threshold={info.working} />
                    </div>
                  ) : (
                    <p className="mt-2 text-soft">{t("No model call yet. The context is filled by the first question.")}</p>
                  )}
                </section>

                <section className="grid gap-4 sm:grid-cols-[auto_1fr]">
                  <div>
                    <div className="font-serif text-3xl font-semibold tabular-nums">{parts ? `${ratio.toFixed(1)}×` : "–"}</div>
                    <div className="text-soft">
                      {!parts
                        ? t("The breakdown is recorded with each model call from now on. Send a question to see it.")
                        : shortening === "significant"
                          ? t("Shortened by about {pct}%: the model reads less than the full history.", { pct: savedPct })
                          : shortening === "slight"
                            ? t("Shortened a little (about {pct}%): the model reads almost the full history.", { pct: savedPct })
                            : t("Not shortened: the model reads the full history.")}
                    </div>
                  </div>
                  <dl className="grid grid-cols-[1fr_auto] gap-x-4 gap-y-1 self-start tabular-nums">
                    <dt className="text-soft">{t("Current context")}</dt>
                    <dd>{formatTokens(latest.used)}</dd>
                    <dt className="text-soft">{t("Full history")}</dt>
                    <dd>{parts ? formatTokens(fullShown) : "–"}</dd>
                    <dt className="text-soft">{t("Questions")}</dt>
                    <dd>{turns.length}</dd>
                    <dt className="text-soft">{t("Model calls")}</dt>
                    <dd>{totals.calls}</dd>
                  </dl>
                </section>

                {parts && (
                  <section>
                    <div className="flex items-center justify-between">
                      <h3 className="text-xs font-medium uppercase tracking-wider text-soft">{t("Where the tokens go")}</h3>
                      <span className="rounded border border-line px-1.5 text-xs text-soft">{t("Local estimate")}</span>
                    </div>
                    <div className="mt-3 flex flex-wrap items-center gap-6">
                      <Ring
                        parts={PARTS.map((p) => ({ label: p.label, value: values[p.key], hex: p.hex }))}
                        total={Math.max(latest.used, 1)}
                        centre={formatTokens(latest.used)}
                        estimated={t("reported")}
                      />
                      <ul className="min-w-0 flex-1 space-y-1.5">
                        {PARTS.map((p) => (
                          <li key={p.key} className="flex items-center justify-between gap-3">
                            <span className="flex min-w-0 items-center gap-2">
                              <span className="size-2.5 shrink-0 rounded-full" style={{ background: p.hex }} aria-hidden="true" />
                              <span className="truncate">{t(p.label)}</span>
                            </span>
                            <span className="shrink-0 tabular-nums text-soft">
                              {values[p.key] > 0 ? `~${formatTokens(values[p.key])}` : "0"}
                              {values[p.key] > 0 ? ` · ${Math.round((values[p.key] / Math.max(latest.used, 1)) * 100)}%` : ""}
                            </span>
                          </li>
                        ))}
                      </ul>
                    </div>
                    <p className="mt-3 text-xs text-soft">
                      {t("Estimated with the {encoding} tokenizer. The input count is the one the model service reports.", { encoding: parts.tokenizer })}
                    </p>
                    <p className="mt-1 text-xs text-soft">
                      {t("The parts are counted locally ({est} in all) and scaled to the {reported} the service reported. The full history is scaled the same way.", {
                        est: formatTokens(counted),
                        reported: formatTokens(latest.used),
                      })}
                    </p>
                    {info.max && (
                      <p className="mt-1 text-xs text-soft">
                        {t("The service's model list gives {max} as the most {model} takes, and {working} as its working window.", {
                          model: latest.model,
                          max: formatTokens(info.max),
                          working: info.working ? formatTokens(info.working) : "–",
                        })}
                      </p>
                    )}
                  </section>
                )}

                <section className="space-y-1 border-t border-line pt-4 text-soft">
                  <p className="font-medium text-ink">{t("Latest request")}</p>
                  <p>{t("Model {model}{effort}", { model: latest.model, effort: latest.effort ? ` · ${latest.effort}` : "" })}</p>
                  <p className="tabular-nums">
                    {t("Input {input} · output {output}{reasoning}", {
                      input: formatTokens(latest.used),
                      output: latest.output != null ? formatTokens(latest.output) : "–",
                      reasoning: latest.reasoning ? ` · ${t("reasoning {n}", { n: formatTokens(latest.reasoning) })}` : "",
                    })}
                    {latest.cached ? ` · ${t("cached {n}", { n: formatTokens(latest.cached) })}` : ""}
                  </p>
                  <p>{t("Took {n} s", { n: Math.round(latest.seconds) })}</p>
                  <p className="pt-2">
                    {t("{calls} model calls sent {input} input tokens and received {output} output tokens in total. Each call resends the conversation, so this total is more than the context.", {
                      calls: totals.calls,
                      input: formatTokens(totals.input),
                      output: formatTokens(totals.output),
                    })}
                  </p>
                  <p>{t("Each call carries the whole conversation, so the input grows with it. A new conversation starts with an empty context.")}</p>
                </section>
              </div>
            )}
          </div>
        </div>
      )}
    </>
  );
}
