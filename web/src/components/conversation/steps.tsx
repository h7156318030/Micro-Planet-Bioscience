"use client";

import { Markdown } from "@/components/ui/markdown";
import { useMemo, useState } from "react";
import { CodeBlock } from "@/components/conversation/code";
import { LazyDetails } from "@/components/conversation/lazy-details";
import { ActivityPhaseIcon, ArtifactLink, AssistantBadge, CopyButton, EventView, OutputText, looksFailed, preview } from "@/components/conversation/events";
import type { AgentEvent } from "@/lib/api";
import { codeLanguageLabel } from "@/lib/kernel-variables";
import { codeTitle, handoffEvents } from "@/lib/process-summary";
import { clock } from "@/lib/workspace";
import { tr, useI18n } from "@/lib/i18n";

/** What a piece of code is doing, in words a reader can follow (the official app shows "Searching literature…" cards). */
const KINDS: { re: RegExp; label: string; badge: string }[] = [
  { re: /^(?:#[^\n]*\n)?read_file\(/, label: "Read a file", badge: "File" },
  { re: /^(?:#[^\n]*\n)?search_files\(/, label: "Search files", badge: "File" },
  { re: /^(?:#[^\n]*\n)?(?:edit_file|write_file)\(/, label: "Change a file", badge: "File" },
  { re: /\bapp_inventory\(/, label: "Check what the app has", badge: "System" },
  { re: /\brun_steps\(/, label: "Run several steps", badge: "Steps" },
  { re: /\bbrowser_\w+\(/, label: "Browser step", badge: "Browser" },
  { re: /\b(?:word|excel|ppt|ui|computer)_\w+\(/, label: "App step", badge: "App" },
  { re: /\b(author_papers|openalex_author_candidates)\b/, label: "Search author papers", badge: "Literature" },
  { re: /\b(pubmed_search|paper_abstracts|query_pubmed)\b/, label: "Search PubMed", badge: "Literature" },
  { re: /\beuropepmc_search\b/, label: "Search Europe PMC (incl. preprints)", badge: "Literature" },
  { re: /\b(query_arxiv|query_scholar)\b/, label: "Search literature", badge: "Literature" },
  { re: /\bweb_search\b|\bsearch_google\b|\badvanced_web_search_claude\b/, label: "Web search", badge: "Web" },
  { re: /\b(read_webpage|extract_url_content|extract_pdf_content)\b/, label: "Read web page", badge: "Web" },
  { re: /matplotlib|seaborn|plotly|plt\./, label: "Plotting", badge: "Chart" },
  { re: /read_csv|read_excel|pandas|scanpy|anndata|numpy/, label: "Data analysis", badge: "Data" },
  { re: /\bbiomni\.tool\.|from biomni/, label: "Call a Biomni tool", badge: "Tool" },
];

const CALL = /\b(author_papers|openalex_author_candidates|pubmed_search|paper_abstracts|query_pubmed|europepmc_search|query_arxiv|query_scholar|web_search|search_google|advanced_web_search_claude|read_webpage|extract_url_content|extract_pdf_content)\(([^)]*)\)/;


/** A direct tool call is shown as name({"query": "...", ...}): its arguments by name, or null when the code is not such a call. Read as JSON, so a bracket inside a query does not cut it. */
function jsonInputs(code: string): [string, string][] | null {
  const m = /^(?:#[^\n]*\n)?\w+\((\{[\s\S]*\})\)\s*$/.exec(code.trim());
  if (!m) return null;
  try {
    return Object.entries(JSON.parse(m[1]) as Record<string, unknown>)
      .slice(0, 5)
      .map(([k, v]) => [k, typeof v === "string" ? v : JSON.stringify(v)]);
  } catch {
    return null;
  }
}

export function describeCode(code: string): { label: string; badge: string; inputs: [string, string][] } {
  const m = CALL.exec(code);
  // the function actually called decides the label; the imports alone (web_search AND read_webpage) are ambiguous
  const kind = (m && KINDS.find((k) => k.re.test(m[1]))) || KINDS.find((k) => k.re.test(code));
  const inputs: [string, string][] = [];
  const named = jsonInputs(code);
  if (named) inputs.push(...named);
  else if (m) {
    const args = m[2];
    const re = /(?:(\w+)\s*=\s*)?("(?:[^"\\]|\\.)*"|'(?:[^'\\]|\\.)*'|[\w.\-]+)/g;
    let a: RegExpExecArray | null;
    let pos = 0;
    while ((a = re.exec(args)) && inputs.length < 5) {
      const val = a[2].replace(/^["']|["']$/g, "");
      inputs.push([a[1] ?? (pos++ === 0 ? tr("query") : tr("argument {n}", { n: pos })), val]);
    }
  }
  return { label: codeTitle(code) || (kind?.label ?? "Run code"), badge: kind?.badge ?? "Code", inputs };
}

export type SourceCard = { n: number; kind: "paper" | "web"; title: string; meta: string; by?: string; id?: string; doi?: string; url?: string; note?: string };

/** Pull numbered source cards out of a tool's printed output (the fixed layouts of lit.py and web.py). */
export function parseSources(text: string): SourceCard[] {
  const lines = text.split(/\r?\n/);
  const out: SourceCard[] = [];
  for (let i = 0; i < lines.length; i++) {
    const L = lines[i];
    let m: RegExpExecArray | null;
    if ((m = /^(?:PMID|MED|PPR|PMC): ?(\S+) \| (.+)$/.exec(L)) || (m = /^PMID: (\d+) \| (.+)$/.exec(L))) {
      const parts = m[2].split(" | ");
      const doi = parts.find((p) => p.startsWith("DOI: "))?.slice(5);
      const rest = parts.filter((p) => !p.startsWith("DOI: ") && !p.startsWith("["));
      const card: SourceCard = { n: out.length + 1, kind: "paper", title: rest[0] ?? "", by: rest[1], meta: rest[2] ?? "", id: m[1], doi };
      const next = (lines[i + 1] ?? "").trim();
      // Older outputs printed these labels in Chinese; both spellings are read.
      if (/^(Affiliation|Abstract|作者单位|摘要):/.test(next)) card.note = next;
      out.push(card);
    } else if ((m = /^\[(\d+)\] (.+?) \| (\S+)$/.exec(L)) && /^\s+https?:\/\//.test(lines[i + 1] ?? "")) {
      out.push({ n: out.length + 1, kind: "web", title: m[2], meta: m[3], url: lines[i + 1].trim(), note: (lines[i + 2] ?? "").trim() });
    }
  }
  return out;
}

function Sources({ cards }: { cards: SourceCard[] }) {
  const { t } = useI18n();
  const [all, setAll] = useState(false);
  const shown = all ? cards : cards.slice(0, 8);
  return (
    <div className="space-y-2">
      <p className="text-xs text-soft">{t("{n} sources recorded, which can be cited in the answer", { n: cards.length })}</p>
      <ol className="space-y-2">
        {shown.map((c) => {
          const href = c.kind === "web" ? c.url : c.doi ? `https://doi.org/${c.doi}` : c.id ? `https://pubmed.ncbi.nlm.nih.gov/${c.id}/` : undefined;
          return (
            <li key={c.n} className="rounded-lg border border-line bg-card p-2.5 text-sm">
              <div className="flex items-center gap-2 text-xs text-soft">
                <span className="font-mono">[{c.n}]</span>
                <span className="rounded bg-codebg px-1.5 py-0.5">{c.kind === "web" ? t("Web") : t("Literature")}</span>
                <span className="truncate">{c.meta}</span>
              </div>
              <a href={href} target="_blank" rel="noreferrer" className="mt-1 block font-medium leading-snug text-accent hover:underline">
                {c.title}
              </a>
              {c.by && <div className="mt-0.5 text-xs text-soft">{c.by}</div>}
              {c.note && <div className="mt-1 line-clamp-3 text-xs text-soft">{c.note}</div>}
              {c.kind === "paper" && c.id && <div className="mt-1 font-mono text-xs text-soft">PMID: {c.id}{c.doi ? ` · DOI: ${c.doi}` : ""}</div>}
            </li>
          );
        })}
      </ol>
      {cards.length > 8 && (
        <button type="button" onClick={() => setAll(!all)} className="text-xs text-accent hover:underline">
          {all ? t("Collapse") : t("Show all {n}", { n: cards.length })}
        </button>
      )}
    </div>
  );
}

type Step = { key: number; narration?: string; code?: Extract<AgentEvent, { type: "code" }>; obs?: Extract<AgentEvent, { type: "observation" }> };

function StepCard({ step, turnId, running }: { step: Step; turnId: string; running: boolean }) {
  const { t, lang } = useI18n();
  const code = step.code;
  // describeCode builds labels in the current language, so the memo is also keyed on it
  const d = useMemo(() => describeCode(code?.code ?? ""), [code?.code, lang]);
  const cards = useMemo(() => (step.obs ? parseSources(step.obs.text) : []), [step.obs]);
  const failed = step.obs ? looksFailed(step.obs.text) : false;
  const secs = (step.obs?.elapsed ?? code?.elapsed) as number | undefined;
  const arts = step.obs?.artifacts ?? [];
  const long = (step.obs?.text.length ?? 0) > 4000;
  return (
    <div id={`ev-${turnId}-${step.obs?.seq ?? code?.seq ?? step.key}`}>
      <LazyDetails
        className={`group rounded-md border bg-card/60 transition-colors ${failed ? "border-warn/50" : "border-transparent hover:border-line"}`}
        summaryClassName="flex cursor-pointer select-none items-center gap-2 px-2 py-1 text-xs marker:content-none"
        summary={
          <>
          {!(running && !step.obs) && (
            <span className={`shrink-0 ${failed ? "text-warn" : "text-accent"}`}>{failed ? "✗" : "✓"}</span>
          )}
          <span className="shrink-0 rounded bg-codebg px-1.5 py-0.5 text-[11px] text-soft">{t(d.badge)}</span>
          <span className="min-w-0 max-w-[55%] shrink-0 truncate font-medium text-ink" title={step.narration ? preview(step.narration, 240) : undefined}>{t(d.label)}</span>
          <span className="min-w-0 flex-1 truncate text-soft">{d.inputs[0] ? `${d.inputs[0][1]}` : codeTitle(code?.code ?? "") ? "" : preview(code?.code ?? "", 50)}</span>
          {running && !step.obs ? (
            <span className="shrink-0 text-[11px] text-accent">{t("Running…")}</span>
          ) : (
            secs !== undefined && secs > 0.05 && <span className="shrink-0 tabular-nums text-[11px] text-soft">{secs.toFixed(1)}s</span>
          )}
          <span className="inline-block shrink-0 text-[10px] text-soft transition-transform group-open:rotate-90">▸</span>
          </>
        }
      >
        <div className="space-y-2.5 border-t border-line/70 px-2.5 py-2.5">
          {step.narration && <p className="text-xs text-ink-2">{preview(step.narration, 240)}</p>}
          <section>
            <h4 className="mb-1 text-[11px] font-medium text-soft">{t("Input")}</h4>
            {d.inputs.length > 0 && (
              <dl className="mb-2 grid grid-cols-[auto_1fr] gap-x-3 gap-y-1 rounded-md bg-codebg p-2 text-xs">
                {d.inputs.map(([k, v], i) => (
                  <div key={i} className="contents">
                    <dt className="text-[11px] text-soft">{k}</dt>
                    <dd className="break-words">{v}</dd>
                  </div>
                ))}
              </dl>
            )}
            {code && (
              <details className="rounded-md border border-line">
                <summary className="cursor-pointer px-2 py-1 text-xs text-soft">{t("Code ({language})", { language: codeLanguageLabel(code.language) })}</summary>
                <div className="px-2 pb-2">
                  <div className="mb-1 flex justify-end">
                    <CopyButton text={code.code} />
                  </div>
                  <CodeBlock code={code.code} />
                </div>
              </details>
            )}
          </section>
          {step.obs && (
            <section>
              <h4 className="mb-1 text-[11px] font-medium text-soft">{t("Output")}</h4>
              {cards.length > 0 && <Sources cards={cards} />}
              <details className={cards.length ? "mt-2 rounded-md border border-line" : "rounded-md border border-line"}>
                <summary className="cursor-pointer px-2 py-1 text-xs text-soft">{t("Raw output")}</summary>
                <div className="p-2">
                  <OutputText text={long ? `${step.obs.text.slice(0, 4000)}\n${t("…(truncated, {n} characters in all)", { n: step.obs.text.length })}` : step.obs.text} className="rounded-md bg-codebg p-2.5" />
                </div>
              </details>
              {arts.length > 0 && (
                <div className="mt-2 flex flex-wrap gap-2">
                  {arts.map((a) => (
                    <ArtifactLink key={a.path} a={a} />
                  ))}
                </div>
              )}
            </section>
          )}
        </div>
      </LazyDetails>
    </div>
  );
}

type SubEvent = Extract<AgentEvent, { type: "subagent" }>;

/** A delegated sub-task: one collapsible card with its own steps nested inside and its answer when it finishes. */
function SubagentCard({ ev, kids, turnId, live }: { ev: SubEvent; kids: AgentEvent[]; turnId: string; live: boolean }) {
  const { t } = useI18n();
  const running = ev.status === "running";
  const failed = ev.status === "failed";
  return (
    <div id={`ev-${turnId}-${ev.seq}`} className="space-y-1.5">
      <details className={`group rounded-lg border bg-card ${failed ? "border-warn" : "border-line"}`}>
        <summary className="flex cursor-pointer select-none items-center gap-2 px-3 py-2 text-sm marker:content-none">
          <span className="inline-block text-xs text-soft transition-transform group-open:rotate-90">▸</span>
          <span className="shrink-0 rounded bg-accent-soft px-1.5 py-0.5 text-xs text-accent">{t("Sub-agent")}</span>
          <span className="min-w-0 flex-1 truncate font-medium" title={ev.task}>{ev.title || ev.task || t("Sub-task")}</span>
          {running ? (
            <span className="pulse shrink-0 text-xs text-accent">
              {t("Running…")}
              {kids.length > 0 && ` ${t("{n} steps", { n: kids.filter((k) => k.type === "code" || k.type === "tool").length })}`}
            </span>
          ) : (
            <span className={`shrink-0 text-xs ${failed ? "text-warn" : "text-soft"}`}>
              {failed ? t("Failed") : t("{n} steps", { n: ev.steps ?? 0 })}
              {ev.seconds ? ` · ${t("{n} s", { n: Math.round(ev.seconds) })}` : ""}
            </span>
          )}
        </summary>
        <div className="space-y-2 border-t border-line px-3 py-3">
          {ev.task && <p className="text-xs text-soft">{ev.task}</p>}
          {kids.length > 0 && <StepCards items={kids} turnId={turnId} live={live && running} />}
          {ev.answer && (
            <div className="md text-sm">
              <Markdown>{ev.answer}</Markdown>
            </div>
          )}
        </div>
      </details>
    </div>
  );
}

/** The working trace as short narrations plus one card per tool call, instead of a stack of code and output blocks. */
export function StepCards({ items, turnId, live }: { items: AgentEvent[]; turnId: string; live: boolean }) {
  const nodes: React.ReactNode[] = [];
  let narration: string | undefined;
  let current: Step | null = null;
  // a sub-agent sends a "running" and then a "done" or "failed" event under one id: fold them into one card with its latest state
  const merged = new Map<string, SubEvent>();
  for (const ev of items) {
    if (ev.type !== "subagent") continue;
    const prev = merged.get(ev.id);
    merged.set(ev.id, prev ? { ...prev, ...ev, task: ev.task || prev.task, title: ev.title || prev.title } : ev);
  }
  // steps a sub-agent made are shown inside its card, not on the main trace
  const kids = new Map<string, AgentEvent[]>();
  for (const ev of items) if (ev.sub && merged.has(ev.sub)) kids.set(ev.sub, [...(kids.get(ev.sub) ?? []), ev]);
  const cardShown = new Set<string>();
  // the card stands for a sub-agent: the call that started it, its "started" reply, and the waiting call with its reply are left out
  const hidden = handoffEvents(items);
  const flush = (last: boolean) => {
    if (current) {
      nodes.push(<StepCard key={`s${current.key}`} step={current} turnId={turnId} running={live && last} />);
      current = null;
    }
  };
  items.forEach((ev, idx) => {
    if ((ev.sub && merged.has(ev.sub)) || hidden.has(ev)) return;
    if (ev.type === "subagent") {
      flush(false);
      if (!cardShown.has(ev.id)) {
        cardShown.add(ev.id);
        nodes.push(<SubagentCard key={`a${ev.id}`} ev={merged.get(ev.id) ?? ev} kids={kids.get(ev.id) ?? []} turnId={turnId} live={live} />);
      }
    } else if (ev.type === "reasoning") {
      flush(false);
      narration = ev.text;
    } else if (ev.type === "code") {
      flush(false);
      current = { key: ev.seq, narration, code: ev };
      narration = undefined;
    } else if (ev.type === "observation") {
      if (current && !(current as Step).obs) (current as Step).obs = ev;
      else {
        flush(false);
        current = { key: ev.seq, obs: ev };
      }
      flush(idx === items.length - 1);
    } else {
      flush(false);
      nodes.push(
        <div key={`e${ev.seq}`} id={`ev-${turnId}-${ev.seq}`}>
          <EventView ev={ev} turnId={turnId} />
        </div>,
      );
    }
  });
  flush(true);
  if (narration) nodes.push(<p key="tail" className="truncate px-0.5 text-sm" title={preview(narration, 240)}>{preview(narration, 240)}</p>);
  return <>{nodes}</>;
}

/** What the model is writing right now: stream real Markdown answers live in place; keep thinking/legacy code in a compact collapsed pill. */
export function LiveDraft({ text, elapsedSeconds }: { text: string; elapsedSeconds?: number }) {
  const { t } = useI18n();
  const isThinking = text.startsWith("<think>");
  const isLegacyCode = /<execute>/.test(text) && !text.includes("<solution>");
  if (!isThinking && !isLegacyCode) {
    const solAt = text.indexOf("<solution>");
    const body = (solAt >= 0 ? text.slice(solAt + "<solution>".length) : text).replace(/<\/solution>[\s\S]*$/, "").trim();
    if (body) {
      return (
        <section data-answer aria-live="polite" className="pt-1">
          <div className="md">
            <Markdown>{body}</Markdown>
          </div>
        </section>
      );
    }
  }
  // Claude/ChatGPT-style compact live status pill: collapsed by default so thinking/tool code never floods the chat viewport.
  const thinking = isThinking;
  const clean = text
    .replace(/<\/?(execute|solution|observation)>|<think>/g, "\n")
    .replace(thinking ? /\*\*/g : /(?!)/g, "")
    .replace(/^\s+/, "")
    .slice(-700);
  if (!clean.trim()) return null;
  const writingCode = isLegacyCode;
  const execTitle = writingCode ? codeTitle(text.slice(text.lastIndexOf("<execute>") + "<execute>".length)) : "";
  const statusLabel = thinking ? t("Thinking…") : writingCode ? (execTitle || t("Running tool…")) : t("Working…");
  return (
    <div className="flex items-start gap-2">
      <div className="mt-1 shrink-0">
        <AssistantBadge live />
      </div>
      <details className="group min-w-0 max-w-full">
        <summary className="inline-flex max-w-full cursor-pointer select-none items-center gap-2 rounded-lg border border-line/60 bg-panel/55 px-2.5 py-1 text-[13px] text-soft transition-colors hover:border-line hover:bg-panel hover:text-ink marker:content-none">
          <ActivityPhaseIcon phase={thinking ? "thinking" : writingCode ? "executing" : "thinking"} />
          <span className="mp-shimmer truncate font-medium">{statusLabel}</span>
          {elapsedSeconds !== undefined && elapsedSeconds > 0 && (
            <span className="shrink-0 tabular-nums text-accent">· {clock(Math.max(0, Math.round(elapsedSeconds)))}</span>
          )}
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
            className="shrink-0 text-soft transition-transform duration-150 group-open:rotate-90"
          >
            <path d="m9 6 6 6-6 6" />
          </svg>
        </summary>
        <div className="mt-2 ml-2 max-h-36 overflow-y-auto border-l-2 border-line/80 pl-3">
          {thinking ? (
            <p className="whitespace-pre-wrap break-words text-xs leading-snug text-soft">{clean}</p>
          ) : (
            <pre className="whitespace-pre-wrap break-words font-mono text-code leading-snug text-soft">{clean}</pre>
          )}
        </div>
      </details>
    </div>
  );
}
