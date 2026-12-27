"use client";

import { useRef, useState } from "react";
import { LazyDetails } from "@/components/conversation/lazy-details";
import { Markdown } from "@/components/ui/markdown";
import { AnswerCard } from "@/components/conversation/answer";
import { CheckCard } from "@/components/conversation/check-card";
import { CodeBlock } from "@/components/conversation/code";
import { usePreview } from "@/components/results/file-preview";
import { fileUrl, type AgentEvent, type Artifact, type PlanStep } from "@/lib/api";
import type { Source } from "@/lib/citations";
import { tr, useI18n } from "@/lib/i18n";
import { problemList } from "@/lib/checks";
import { codeLanguageLabel } from "@/lib/kernel-variables";
import { checkText, serverText } from "@/lib/server-text";
import { inferActivityPhase, processSummary, type ActivityPhase } from "@/lib/process-summary";
import { clock } from "@/lib/workspace";

/** Human-readable name for a tool the model ran by itself. */
function toolName(tool: string): string {
  if (tool === "web_search") return tr("Web search");
  if (tool === "shell") return tr("Shell");
  if (tool.startsWith("codex_apps.")) return tr("ChatGPT app · {name}", { name: tool.slice("codex_apps.".length).replace(".", " · ") });
  return tr("Tool {name}", { name: tool });
}

/** First non-empty line, shortened, for folded summaries. */
export function preview(text: string, max = 70) {
  const line = text.split(/\r?\n/).map((l) => l.trim()).find(Boolean) ?? "";
  return line.length > max ? `${line.slice(0, max)}…` : line;
}

export function seconds(n?: number) {
  return n === undefined ? "" : ` · ${n.toFixed(1)}s`;
}

/** The small line icons used beside a message: copy (and its check), pencil, and an arrow back into the input box. */
export function ActionIcon({ name }: { name: "copy" | "check" | "pencil" | "back" }) {
  const shapes = {
    copy: (
      <>
        <rect x="9" y="9" width="11" height="11" rx="2" />
        <path d="M5 15V6a2 2 0 0 1 2-2h9" />
      </>
    ),
    check: <path d="M5 12.5l4.5 4.5L19 7.5" />,
    pencil: (
      <>
        <path d="M4 20h4L19 9l-4-4L4 16v4z" />
        <path d="M13.5 6.5l4 4" />
      </>
    ),
    back: (
      <>
        <path d="M9 14L4 9l5-5" />
        <path d="M4 9h10a6 6 0 0 1 0 12h-3" />
      </>
    ),
  };
  return (
    <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      {shapes[name]}
    </svg>
  );
}

/** Copies the text. `icon` shows the copy icon instead of the words; the label then becomes its tooltip and accessible name. */
export function CopyButton({ text, label, icon }: { text: string; label?: string; icon?: boolean }) {
  const { t } = useI18n();
  const [done, setDone] = useState(false);
  const name = label ?? t("Copy");
  return (
    <button
      type="button"
      title={icon ? (done ? t("Copied") : name) : undefined}
      aria-label={icon ? name : undefined}
      className={icon ? "grid size-7 place-items-center rounded-md text-soft hover:bg-card hover:text-ink" : "text-xs text-soft hover:text-ink"}
      onClick={async () => {
        await navigator.clipboard.writeText(text);
        setDone(true);
        setTimeout(() => setDone(false), 1200);
      }}
    >
      {icon ? <ActionIcon name={done ? "check" : "copy"} /> : done ? t("Copied") : name}
    </button>
  );
}

const TAG_STYLE = {
  reasoning: "bg-codebg text-soft",
  code: "bg-accent-soft text-accent",
  output: "bg-codebg text-ink",
  tool: "bg-accent-soft text-accent",
  error: "bg-codebg text-warn",
} as const;

function Fold({
  title,
  children,
  open = false,
  tag,
  tone = "reasoning",
}: {
  title: string;
  children: React.ReactNode;
  open?: boolean;
  tag?: string;
  tone?: keyof typeof TAG_STYLE;
}) {
  return (
    <details open={open} className={`group rounded-xl border bg-card shadow-xs ${tone === "error" ? "border-warn/70" : "border-line"}`}>
      <summary className="cursor-pointer select-none break-words px-3.5 py-2 text-[13px] text-soft marker:content-none [overflow-wrap:anywhere] hover:text-ink">
        <span className="mr-2 inline-block text-xs transition-transform group-open:rotate-90">▸</span>
        {tag && <span className={`mr-2 rounded-md px-1.5 py-0.5 text-[11px] font-medium ${TAG_STYLE[tone]}`}>{tag}</span>}
        {title}
      </summary>
      <div className="border-t border-line/80 px-3.5 py-2.5">{children}</div>
    </details>
  );
}

/** Output that looks like a Python failure, so the step can be flagged. */
export function looksFailed(text: string): boolean {
  return /Traceback \(most recent call last\)|^\s*Error[: ]|\b(?:\w+Error|Exception):/m.test(text);
}

/** A picture a working step made: a small chip with its name. The full picture is in the figures under the answer and opens in the preview. */
export function FigureChip({ a }: { a: Artifact }) {
  const open = usePreview();
  return (
    <button
      type="button"
      title={a.name}
      onClick={() => (open ? open(a) : window.open(fileUrl(a.path), "_blank", "noopener"))}
      className="inline-flex max-w-full items-center gap-1.5 rounded-md border border-line bg-card px-2 py-1 text-xs text-ink hover:border-accent"
    >
      <span aria-hidden="true">🖼</span>
      <span className="truncate">{a.name}</span>
    </button>
  );
}

export function ArtifactLink({ a }: { a: Artifact }) {
  const { t } = useI18n();
  const open = usePreview();
  const onClick = (e: React.MouseEvent) => {
    if (open && !e.ctrlKey && !e.metaKey) {
      e.preventDefault();
      open(a);
    }
  };
  if (a.kind === "image") {
    return (
      <a href={fileUrl(a.path)} target="_blank" rel="noreferrer" className="block" onClick={onClick}>
        {/* eslint-disable-next-line @next/next/no-img-element */}
        <img src={fileUrl(a.path)} alt={a.name} className="max-h-60 rounded-md border border-line bg-white" />
        <span className="mt-0.5 block truncate text-xs text-soft">{a.name}</span>
      </a>
    );
  }
  const icon = { pdf: "PDF", table: "Table", html: "Page", text: "Text" }[a.kind as "pdf" | "table" | "html" | "text"];
  return (
    <a
      href={fileUrl(a.path)}
      target="_blank"
      rel="noreferrer"
      onClick={onClick}
      className="flex items-center gap-2 rounded-md border border-line bg-card px-2.5 py-1.5 text-sm hover:border-accent"
    >
      <span className="rounded bg-codebg px-1.5 text-xs text-soft">{t(icon)}</span>
      <span className="truncate">{a.name}</span>
    </a>
  );
}

/** The whole working trace as one folded bar (open while the task runs), instead of a column of cards. */
/** A tool's output or code. A few lines at first, the rest on "Show all": the page scrolls, not a box inside the answer (S5-1). */
export function OutputText({ text, className = "", clampLines = 12 }: { text: string; className?: string; clampLines?: number }) {
  const { t } = useI18n();
  const [open, setOpen] = useState(false);
  const lines = text.split(/\r?\n/).length;
  const long = lines > clampLines || text.length > 1200;
  return (
    <div>
      <pre className={`${className} whitespace-pre-wrap font-mono text-code leading-snug ${long && !open ? "max-h-56 overflow-hidden" : ""}`}>{text}</pre>
      {long && (
        <button type="button" onClick={() => setOpen((o) => !o)} className="mt-1 text-xs text-soft hover:text-accent">
          {open ? t("Show less") : t("Show all {n} lines", { n: lines })}
        </button>
      )}
    </div>
  );
}

/** Compact leading assistant badge: static brand planet mark (the header keeps the single running dot). */
export function AssistantBadge({ live: _live = false }: { live?: boolean }) {
  void _live;
  return (
    <span className="inline-flex size-5 shrink-0 items-center justify-center rounded-md bg-accent-soft text-accent" aria-hidden="true">
      <svg width="13" height="13" viewBox="0 0 28 28">
        <circle cx="14" cy="14" r="11.5" fill="none" stroke="currentColor" strokeWidth="2.2" />
        <path d="M14 5.5c-4.2 2.6-5.6 7.4-3 11.2 1.6 2.3 4.6 3.4 7.2 2.2M14 5.5c3.4 1.6 5 5.2 3.8 8.4" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" />
        <circle cx="14" cy="14" r="2.2" fill="currentColor" />
      </svg>
    </span>
  );
}

/** Minimal animated state icon inspired by Google Gemini / Claude run-progress indicators. */
export function ActivityPhaseIcon({ phase }: { phase: ActivityPhase }) {
  if (phase === "thinking") {
    return (
      <svg width="14" height="14" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true" className="mp-sparkle shrink-0 text-accent">
        <path d="M12 2.5C12.7 7.8 16.2 11.3 21.5 12C16.2 12.7 12.7 16.2 12 21.5C11.3 16.2 7.8 12.7 2.5 12C7.8 11.3 11.3 7.8 12 2.5Z" />
      </svg>
    );
  }
  if (phase === "searching") {
    return (
      <svg width="13.5" height="13.5" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.1" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true" className="pulse shrink-0 text-accent">
        <circle cx="11" cy="11" r="7" />
        <path d="m20 20-3.5-3.5" />
      </svg>
    );
  }
  if (phase === "plotting") {
    return (
      <svg width="13.5" height="13.5" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.1" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true" className="pulse shrink-0 text-accent">
        <path d="M4 19h16" />
        <path d="M7 15v-4M12 15V7M17 15v-6" />
      </svg>
    );
  }
  if (phase === "executing") {
    return (
      <svg width="13.5" height="13.5" viewBox="0 0 24 24" fill="none" aria-hidden="true" className="shrink-0 animate-spin text-accent">
        <circle cx="12" cy="12" r="8.5" stroke="currentColor" strokeWidth="2.4" strokeOpacity="0.22" />
        <path d="M20.5 12a8.5 8.5 0 0 0-8.5-8.5" stroke="currentColor" strokeWidth="2.4" strokeLinecap="round" />
      </svg>
    );
  }
  return (
    <svg width="13.5" height="13.5" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.3" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true" className="shrink-0 text-accent">
      <path d="M5 12.5l4.5 4.5L19 7.5" />
    </svg>
  );
}

/** The working steps of one answer, Google/Claude-style: a sleek single-line inline activity pill collapsed by default
 *  both while running and when finished. Shows the REAL total task runtime (not tool-only sum) plus a dynamic state icon. */
export function ProcessGroup({
  items,
  live,
  elapsedSeconds = 0,
  children,
}: {
  items: AgentEvent[];
  live: boolean;
  elapsedSeconds?: number;
  children: React.ReactNode;
}) {
  const { t } = useI18n();
  const box = useRef<HTMLDivElement>(null);
  const [open, setOpen] = useState(false);
  const { steps, current } = processSummary(items);
  const phase = inferActivityPhase(items, live);
  const failed = items.filter((e) => e.type === "observation" && looksFailed(e.text)).length;
  const setAll = (v: boolean) => box.current?.querySelectorAll("details").forEach((d) => (d.open = v));
  const durationLabel = live || elapsedSeconds > 0 ? clock(Math.max(0, Math.round(elapsedSeconds))) : "";
  const liveLabel =
    phase === "thinking"
      ? t("Thinking…")
      : phase === "searching"
        ? t("Searching…")
        : phase === "plotting"
          ? t("Plotting…")
          : steps > 0
            ? t("Working · {n} steps", { n: steps })
            : t("Working…");
  return (
    <div>
      <div className="flex items-center gap-2">
        <AssistantBadge live={live} />
        <button
          type="button"
          aria-expanded={open}
          onClick={() => setOpen((v) => !v)}
          className={
            live
              ? "inline-flex min-w-0 max-w-full cursor-pointer select-none items-center gap-2 rounded-lg border border-line/60 bg-panel/55 px-2.5 py-1 text-[13px] text-soft transition-colors hover:border-line hover:bg-panel hover:text-ink"
              : "inline-flex min-w-0 max-w-full cursor-pointer select-none items-center gap-2 rounded-lg border border-transparent px-2 py-1 text-[13px] text-soft transition-colors hover:border-line/60 hover:bg-panel/60 hover:text-ink"
          }
        >
          <ActivityPhaseIcon phase={phase} />
          <span className={`shrink-0 font-medium ${live ? "mp-shimmer" : "text-ink-2"}`}>
            {live ? liveLabel : steps > 0 ? t("Used {n} steps", { n: steps }) : t("Show working steps")}
          </span>
          {durationLabel && <span className={`shrink-0 tabular-nums ${live ? "text-accent" : "text-soft"}`}>· {durationLabel}</span>}
          {current && <span className="min-w-0 max-w-[260px] truncate text-soft">· {current}</span>}
          {failed > 0 && <span className="shrink-0 rounded-full bg-warn/10 px-1.5 py-0.5 text-[11px] text-warn">{t("{n} failed", { n: failed })}</span>}
          <svg
            width="13"
            height="13"
            viewBox="0 0 24 24"
            fill="none"
            stroke="currentColor"
            strokeWidth="2"
            strokeLinecap="round"
            strokeLinejoin="round"
            aria-hidden="true"
            className={`shrink-0 text-soft transition-transform duration-150 ${open ? "rotate-90" : ""}`}
          >
            <path d="m9 6 6 6-6 6" />
          </svg>
        </button>
      </div>
      {open && (
        <div className="mt-2 ml-2 border-l-2 border-line/80 pl-3">
          <div className="mb-1.5 flex items-center justify-between text-[11px] text-soft">
            <span>{t("Tool activity")}</span>
            <div className="flex gap-3">
              <button type="button" onClick={() => setAll(true)} className="hover:text-accent">
                {t("Expand all")}
              </button>
              <button type="button" onClick={() => setAll(false)} className="hover:text-accent">
                {t("Collapse all")}
              </button>
            </div>
          </div>
          <div ref={box} className="max-h-72 space-y-1 overflow-y-auto pr-1">
            {children}
          </div>
        </div>
      )}
    </div>
  );
}

export function PlanView({ steps, live = false }: { steps: PlanStep[]; live?: boolean }) {
  const { t } = useI18n();
  const mark = { todo: "○", done: "✓", failed: "✗" } as const;
  const color = { todo: "text-soft", done: "text-accent", failed: "text-warn" } as const;
  const current = live ? steps.findIndex((s) => s.status === "todo") : -1;
  return (
    <ol className="space-y-1.5 text-sm">
      {steps.map((s, i) => (
        <li key={i} className="flex gap-2" aria-current={i === current ? "step" : undefined}>
          {s.status === "done" ? (
            <span className="mt-0.5 grid h-4 w-4 shrink-0 place-items-center rounded-full bg-accent text-micro leading-none text-white dark:text-black" aria-label={t("Done")}>
              ✓
            </span>
          ) : (
            <span className={`${i === current ? "pulse text-accent" : color[s.status]} w-4 shrink-0 text-center`}>{i === current ? "▶" : mark[s.status]}</span>
          )}
          <span className={s.status === "done" ? "text-soft line-through decoration-line" : i === current ? "font-medium" : ""}>{s.text}</span>
        </li>
      ))}
    </ol>
  );
}

export function EventView({
  ev,
  onReview,
  reviewing,
  hasReview,
  ledger = [],
  sourceText = [],
  turnId = "",
  onFork,
  onSaveWorldModel,
  vote,
  onVote,
  rating,
  onRate,
  callInfo,
  callDetail,
  media,
  deliverables,
  onRevise,
  hideBadge,
}: {
  ev: AgentEvent;
  ledger?: Source[];
  sourceText?: string[];
  onReview?: () => void;
  reviewing?: boolean;
  hasReview?: boolean;
  turnId?: string;
  onFork?: (text: string) => void;
  onSaveWorldModel?: (text: string) => Promise<string | void>;
  vote?: "up" | "down" | null;
  onVote?: (v: "up" | "down" | null) => void;
  rating?: { score: number | null; comment: string } | null;
  onRate?: (score: number | null, comment: string) => void;
  callInfo?: string;
  callDetail?: string;
  media?: Artifact[];
  deliverables?: Artifact[];
  onRevise?: () => void;
  hideBadge?: boolean;
}) {
  const { t } = useI18n();
  switch (ev.type) {
    case "reasoning":
      return (
        <Fold tag={t("Reasoning")} title={preview(ev.text)}>
          <p className="whitespace-pre-wrap text-sm">{ev.text}</p>
        </Fold>
      );
    case "code":
      return (
        <Fold tag={t("Code")} tone="code" title={`${codeLanguageLabel(ev.language)}${seconds(ev.elapsed)} — ${preview(ev.code)}`}>
          <div className="mb-1 flex justify-end">
            <CopyButton text={ev.code} />
          </div>
          <CodeBlock code={ev.code} />
        </Fold>
      );
    case "observation": {
      const long = ev.text.length > 4000;
      const arts = ev.artifacts ?? [];
      return (
        <div className="space-y-2">
          <Fold
            tag={looksFailed(ev.text) ? t("Error") : t("Output")}
            tone={looksFailed(ev.text) ? "error" : "output"}
            title={`${seconds(ev.elapsed).replace(" · ", "")}${arts.length ? ` · ${t("{n} artifacts", { n: arts.length })}` : ""} — ${preview(serverText(ev.text))}`}
          >
            <OutputText text={long ? `${ev.text.slice(0, 4000)}\n${t("…(truncated, {n} characters in all)", { n: ev.text.length })}` : serverText(ev.text)} className="rounded-md bg-codebg p-3" />
          </Fold>
          {arts.some((a) => a.kind === "image") && (
            <div className="flex flex-wrap gap-2">
              {arts
                .filter((a) => a.kind === "image")
                .map((a) => (
                  <FigureChip key={a.path} a={a} />
                ))}
            </div>
          )}
        </div>
      );
    }
    case "tool":
      return (
        <Fold tag={t("Tool")} tone="tool" title={`${toolName(ev.tool)}${ev.query ? ` — ${preview(ev.query, 60)}` : ""}`}>
          {ev.results && ev.results.length > 0 ? (
            <ul className="space-y-2">
              {ev.results.map((r, i) => (
                <li key={`${r.url}-${i}`} className="text-sm">
                  <a href={r.url} target="_blank" rel="noreferrer" className="font-medium text-accent underline">
                    {r.title || r.url}
                  </a>
                  <div className="text-xs text-soft">{r.domain}</div>
                  {r.snippet && <div className="text-xs text-soft">{r.snippet}</div>}
                </li>
              ))}
            </ul>
          ) : (
            <OutputText text={ev.text || t("(no output)")} className="rounded-md bg-codebg p-3" />
          )}
        </Fold>
      );
    case "notice": {
      if (ev.kind === "routing") return <p className="text-xs text-soft">{serverText(ev.text)}</p>;
      if (ev.kind === "plan_check" && ev.plan_check) {
        const pc = ev.plan_check;
        return (
          <aside role="note" className={`my-2 rounded-lg border p-2.5 text-sm ${pc.open.length ? "border-warn/40" : "border-line"}`}>
            <p className={pc.open.length ? "font-medium text-warn" : "text-soft"}>{t("Plan check: {met} of {total} steps met", { met: pc.met, total: pc.total })}</p>
            {pc.open.length > 0 && (
              <ul className="mt-1 list-disc space-y-0.5 pl-5 text-ink-2">
                {pc.open.map((x, i) => (
                  <li key={i}>{x}</li>
                ))}
              </ul>
            )}
          </aside>
        );
      }
      if (ev.kind === "verification" || ev.kind === "delivery") {
        const problems = problemList(ev.problems);
        if (problems.length > 0) {
          return (
            <CheckCard
              title={ev.kind === "delivery" ? t("A file did not pass the delivery check") : t("The answer did not pass the check")}
              problems={problems}
              checked={ev.checked}
              hint={t("The task is sent back once to correct this.")}
            />
          );
        }
      }
      return <p className="text-sm text-warn">{serverText(ev.text)}</p>;
    }
    case "answer":
      return (
        <AnswerCard
          turnId={turnId}
          onFork={onFork}
          onSaveWorldModel={onSaveWorldModel}
          vote={vote}
          onVote={onVote}
          rating={rating}
          onRate={onRate}
          callInfo={callInfo}
          callDetail={callDetail}
          text={ev.text}
          checks={ev.checks}
          fallback={ev.fallback}
          quick={ev.quick}
          ledger={ledger}
          sourceText={sourceText}
          media={media}
          deliverables={deliverables}
          onReview={onReview}
          reviewing={reviewing}
          hasReview={hasReview}
          hideBadge={hideBadge}
        />
      );
    case "review":
      return (
        <section className="rounded-xl border border-line bg-panel p-5">
          <h3 className="mb-1 font-serif text-base font-semibold">
            {ev.text.startsWith("**Result check") ? t("Result check") : t("Independent review")}
          </h3>
          <div className="md text-sm">
            <Markdown>{checkText(ev.text)}</Markdown>
          </div>
          {onRevise && (
            <button type="button" onClick={onRevise} className="mt-3 rounded-md border border-line bg-card px-3 py-1 text-sm hover:border-accent">
              {t("Revise per review")}
            </button>
          )}
        </section>
      );
    case "error": {
      // T20: an error card with its kind, what it means and what to do; the raw message stays in a fold.
      const { title, advice } = ev as { title?: string; advice?: string };
      return (
        <div className="rounded-lg border border-warn/50 bg-card p-3 text-sm">
          <p className="font-medium text-warn">{title ? t(title) : t("Something went wrong")}</p>
          {advice && <p className="mt-1 text-soft">{t(advice)}</p>}
          <details className="mt-2 text-xs text-soft">
            <summary className="cursor-pointer select-none hover:text-accent">{t("Error details")}</summary>
            <p className="mt-1 break-words font-mono">{ev.message}</p>
          </details>
        </div>
      );
    }
    case "cancelled":
      return <p className="text-sm text-soft">{t("Task stopped.")}</p>;
    default:
      return null;
  }
}
